"""Regression tests for the shared sequential/combinational physical contract."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from agents.physical_selection import classify_physical_evaluation, dominates
from rtlbaseline.backends.physical_profiles import (
    COMBINATIONAL_IO,
    SEQUENTIAL_METRICS,
    SINGLE_CLOCK,
    directions_for_keys,
    get_profile,
    metrics_for,
    validate_sdc,
)
from scripts.physical.combinational_cts import ORIGINAL, install


def _sdc(path: Path, *, virtual: bool) -> Path:
    port = "" if virtual else " [get_ports clk]"
    path.write_text(
        f"create_clock -name test_clk -period 40.0{port}\n"
        "set_input_delay -clock test_clk -max 2.0 [all_inputs]\n"
        "set_input_delay -clock test_clk -min 0.0 [all_inputs]\n"
        "set_output_delay -clock test_clk -max 2.0 [all_outputs]\n"
        "set_output_delay -clock test_clk -min 0.0 [all_outputs]\n"
        "set_input_transition 0.1 [all_inputs]\n"
        "set_load 0.01 [all_outputs]\n"
    )
    return path


def test_unknown_profile_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported physical profile"):
        get_profile({"physical": {"profile": "freeform"}})


def test_legacy_profile_remains_five_metrics() -> None:
    assert get_profile({"physical": {}}) == SINGLE_CLOCK
    assert set(metrics_for(SINGLE_CLOCK)) == set(SEQUENTIAL_METRICS)
    assert len(metrics_for(SINGLE_CLOCK)) == 5


def test_combinational_metric_contract_is_exact() -> None:
    assert set(metrics_for(COMBINATIONAL_IO)) == {
        "final_stdcell_area_um2",
        "setup_wns_ns",
        "estimated_power_mw",
    }
    assert directions_for_keys(set(metrics_for(COMBINATIONAL_IO))) is not None
    assert directions_for_keys({"final_stdcell_area_um2"}) is None
    assert directions_for_keys(set(metrics_for(COMBINATIONAL_IO)) | {"hold_wns_ns"}) is None


def test_virtual_sdc_required_for_combinational(tmp_path: Path) -> None:
    validate_sdc(COMBINATIONAL_IO, _sdc(tmp_path / "virtual.sdc", virtual=True), 40.0)
    with pytest.raises(ValueError, match="virtual timing clock"):
        validate_sdc(COMBINATIONAL_IO, _sdc(tmp_path / "ported.sdc", virtual=False), 40.0)
    with pytest.raises(ValueError, match="SDC period differ"):
        validate_sdc(COMBINATIONAL_IO, tmp_path / "virtual.sdc", 20.0)


def test_real_clock_required_for_sequential(tmp_path: Path) -> None:
    validate_sdc(SINGLE_CLOCK, _sdc(tmp_path / "ported.sdc", virtual=False), 40.0)
    with pytest.raises(ValueError, match="driven by a port"):
        validate_sdc(SINGLE_CLOCK, _sdc(tmp_path / "virtual.sdc", virtual=True), 40.0)


def test_cts_guard_only_patches_combinational(tmp_path: Path, monkeypatch) -> None:
    flow = tmp_path / "flow"
    path = flow / "scripts" / "cts.tcl"
    path.parent.mkdir(parents=True)
    source = "source $::env(SCRIPTS_DIR)/load.tcl\n" + ORIGINAL + "\n"
    path.write_text(source)
    pins = tmp_path / "pins.toml"
    pins.write_text('[physical]\nprofile = "combinational_io"\n')
    import scripts.physical.combinational_cts as cts

    monkeypatch.setattr(cts, "PINNED_CTS_BLOB_SHA", cts.git_blob_sha(source.encode()))
    result = install(pins=pins, flow=flow, evidence=tmp_path / "result.json")
    assert result["profile"] == COMBINATIONAL_IO
    assert "[all_registers]" in path.read_text()
    assert ORIGINAL in path.read_text()
    assert (tmp_path / "result.json").is_file()
    with pytest.raises(ValueError, match="differs from reviewed Git blob"):
        install(pins=pins, flow=flow, evidence=tmp_path / "second.json")


def test_sequential_cts_untouched(tmp_path: Path) -> None:
    flow = tmp_path / "flow"
    stage = flow / "scripts" / "cts.tcl"
    stage.parent.mkdir(parents=True)
    stage.write_text(ORIGINAL)
    pins = tmp_path / "pins.toml"
    pins.write_text('[physical]\nprofile = "single_clock"\n')
    receipt = install(pins=pins, flow=flow, evidence=tmp_path / "r.json")
    assert receipt["result_sha256"] == receipt["original_sha256"]
    assert stage.read_text() == ORIGINAL


def _metric(before: float, after: float):
    settings = "a" * 64
    return SimpleNamespace(
        status="COMPARABLE",
        baseline=SimpleNamespace(value=before, endpoint="post_route", settings_sha256=settings),
        candidate=SimpleNamespace(value=after, endpoint="post_route", settings_sha256=settings),
    )


def _evaluation(metrics: dict):
    return SimpleNamespace(
        overall_status="ELIGIBLE",
        formal_equivalence=SimpleNamespace(status="PROVED"),
        stages={"physical_ppa": SimpleNamespace(status="PASS")},
        request=SimpleNamespace(policy=SimpleNamespace(require_physical_ppa_for_eligibility=True)),
        ppa_comparison=SimpleNamespace(metrics=metrics),
    )


def test_combinational_improvement_and_tradeoff() -> None:
    good = {
        "final_stdcell_area_um2": _metric(1200.0, 1000.0),
        "setup_wns_ns": _metric(7.0, 7.2),
        "estimated_power_mw": _metric(0.5, 0.48),
    }
    assert classify_physical_evaluation(_evaluation(good)).status == "IMPROVEMENT"
    regressed = dict(good)
    regressed["estimated_power_mw"] = _metric(0.5, 0.55)
    assert classify_physical_evaluation(_evaluation(regressed)).status == "TRADEOFF"
    incomplete = dict(good)
    incomplete.pop("setup_wns_ns")
    assert classify_physical_evaluation(_evaluation(incomplete)).status == "INCOMPLETE"


def test_pareto_dominance_never_crosses_profiles() -> None:
    combined = {"final_stdcell_area_um2": 50.0, "setup_wns_ns": 5.0, "estimated_power_mw": 0.2}
    other = {**combined, "hold_wns_ns": 1.0, "estimated_fmax_mhz": 100.0}
    assert not dominates(
        {"settings_sha256": "a", "candidate_values": combined},
        {"settings_sha256": "a", "candidate_values": other},
    )


def test_pinned_alu64_profile_and_constraints() -> None:
    project = Path(__file__).resolve().parents[1]
    pins = project / "configs" / "toolchains" / "rtlopt_alu64_orfs.toml"
    if not pins.exists():
        pytest.skip("ALU64 benchmark not staged")
    import tomllib

    with pins.open("rb") as stream:
        info = tomllib.load(stream)
    assert get_profile(info) == COMBINATIONAL_IO
    validate_sdc(COMBINATIONAL_IO, project / info["design"]["constraints"], 40.0)


def test_parser_does_not_invent_clockless_fmax_or_hold(tmp_path: Path) -> None:
    import json

    from rtlbaseline.backends.openroad import parse_openroad_artifact

    suffix = Path("sky130hd") / "example_candidate" / "base"
    logs, reports, results = (tmp_path / name / suffix for name in ("logs", "reports", "results"))
    for folder in (logs, reports, results):
        folder.mkdir(parents=True)
    (logs / "1_synth.json").write_text(
        json.dumps(
            {
                "synth__design__instance__area__stdcell": 100.0,
                "synth__design__instance__count__stdcell": 10,
            }
        )
    )
    (logs / "6_report.json").write_text(
        json.dumps(
            {
                "finish__design__instance__area__stdcell": 110.0,
                "finish__timing__setup__ws": 7.0,
                "finish__timing__drv__setup_violation_count": 0,
                "finish__timing__drv__hold_violation_count": 0,
                "finish__flow__errors__count": 0,
                "finish__design__instance__count__stdcell": 12,
                "finish__design__instance__count__class:tap_cell": 0,
                "finish__design__instance__count__class:fill_cell": 0,
                "finish__design__core__area": 10000.0,
                "finish__design__die__area": 12000.0,
                "finish__design__instance__utilization__stdcell": 0.1,
                "finish__power__total": 0.0005,
                "finish__power__internal__total": 0.0001,
                "finish__power__switching__total": 0.0003,
                "finish__power__leakage__total": 0.0001,
            }
        )
    )
    (logs / "5_2_route.json").write_text(
        json.dumps(
            {
                "detailedroute__route__drc_errors": 0,
                "detailedroute__antenna__violating__nets": 0,
                "detailedroute__antenna__violating__pins": 0,
            }
        )
    )
    (logs / "6_final_lec_check.log").write_text(
        "SAT solver finished: UNSAT\nCircuits are IDENTICAL\n"
    )
    (reports / "6_finish.rpt").write_text("Combinational report\n")
    (results / "6_final.gds").write_bytes(b"not a real GDS; synthetic parsing fixture")
    (results / "6_final.v").write_text("module alu_64bit; endmodule\n")
    (results / "6_final.sdc").write_text("create_clock -name io -period 40.0\n")

    record = parse_openroad_artifact(
        tmp_path,
        top_module="alu_64bit",
        design_nickname="example_candidate",
        physical_profile=COMBINATIONAL_IO,
    )
    assert record["physical_ppa"]["status"] == "PASS"
    assert record["physical_ppa"]["estimated_fmax_mhz"] is None
    assert record["physical_ppa"]["hold_wns_ns"] is None
    assert record["physical_ppa"]["setup_wns_ns"] == 7.0
    with pytest.raises(ValueError, match="Invalid or missing OpenROAD metric"):
        parse_openroad_artifact(
            tmp_path,
            top_module="alu_64bit",
            design_nickname="example_candidate",
            physical_profile=SINGLE_CLOCK,
        )


def test_counter12_multiline_sdc_matches_pinned_clock():
    import tomllib

    root = Path(__file__).resolve().parents[1]
    with (root / "configs/toolchains/openroad_orfs.toml").open("rb") as handle:
        pins = tomllib.load(handle)

    sdc = root / pins["design"]["constraints"]
    period = pins["physical"]["clock_period_ns"]

    validate_sdc(
        get_profile(pins),
        sdc,
        period,
        legacy_untyped="profile" not in pins["physical"],
    )

    # A genuinely mismatched clock period must still fail.
    with pytest.raises(ValueError, match="SDC period differ"):
        validate_sdc(
            get_profile(pins),
            sdc,
            period + 1.0,
            legacy_untyped="profile" not in pins["physical"],
        )
