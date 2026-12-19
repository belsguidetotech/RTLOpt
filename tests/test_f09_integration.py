"""Test integration with existing physical contracts (no EDA invocation)."""

import copy
import tomllib
from pathlib import Path

import pytest

from rtlbaseline.backends.cdc_physical import CLOCKS, POLICY, REG_BITS
from rtlbaseline.backends.physical_profiles import (
    COMBINATIONAL_METRICS,
    SEQUENTIAL_METRICS,
    directions_for_keys,
    get_profile,
    metrics_for,
)
from scripts.physical.ppa_report import GATES, validate


def test_f09_profile_does_not_change_old_profiles():
    assert set(metrics_for("single_clock")) == {
        "final_stdcell_area_um2",
        "setup_wns_ns",
        "hold_wns_ns",
        "estimated_fmax_mhz",
        "estimated_power_mw",
    }
    assert set(metrics_for("combinational_io")) == {
        "final_stdcell_area_um2",
        "setup_wns_ns",
        "estimated_power_mw",
    }
    assert directions_for_keys(set(SEQUENTIAL_METRICS)) is not None
    assert directions_for_keys(set(COMBINATIONAL_METRICS)) is not None
    assert "estimated_fmax_mhz" not in metrics_for("multi_clock")
    assert directions_for_keys(set(metrics_for("multi_clock"))) is not None
    assert (
        directions_for_keys(set(metrics_for("multi_clock")) - {"async_data_max_delay_slack_ns"})
        is None
    )
    root = Path(__file__).resolve().parents[1]
    pins = tomllib.loads((root / "configs/toolchains/cdc_2phase_32_orfs.toml").read_text())
    assert pins["physical"]["qualification_policy"] == POLICY
    assert get_profile(pins) == "multi_clock"
    with pytest.raises(ValueError):
        get_profile({"physical": {"profile": "multi_clock"}})


def qualification_result():
    h = "a" * 64
    evidence = {
        "status": "PASS",
        "register_bits_by_clock": dict(REG_BITS),
        "crossing_bit_counts": {"async_req": 1, "async_ack": 1, "async_data": 32},
        "sta_sha256": h,
        "spef_sha256": h,
    }
    return {
        "schema_version": "rtlrecipe.ppa_result.v1",
        "status": "PASS",
        "verification_status": "PASS",
        "gates": dict.fromkeys(GATES, "PASS"),
        "evidence_level": "worker_validated_results_only",
        "energy": {"status": "NOT_MEASURED"},
        "settings_sha256": h,
        "verification_sha256": h,
        "manifest_sha256": h,
        "physical_profile": "multi_clock",
        "qualification_only": True,
        "design_id": "cdc_2phase_32",
        "candidate_rtl_sha256": h,
        "golden_rtl_sha256": h,
        "clock_period_ns_by_port": dict(CLOCKS),
        "cdc_qualification": {
            "baseline": copy.deepcopy(evidence),
            "candidate": copy.deepcopy(evidence),
        },
        "metrics": {
            n: {
                "status": "COMPARABLE",
                "endpoint": "post_route",
                "settings_sha256": h,
                "baseline": 1.0,
                "candidate": 1.0,
                "absolute_change": 0.0,
                "relative_change_pct": 0.0,
                "unit": u,
                "method": method,
            }
            for n, (u, _, method) in metrics_for("multi_clock").items()
        },
    }


def test_f09_qualification_report_accepted_but_not_selected():
    from agents.physical_selection import classify_worker_result

    report = qualification_result()
    assert validate(report, {}) is report
    with pytest.raises(ValueError, match="qualification"):
        classify_worker_result(report)


@pytest.mark.parametrize(
    "mutation",
    ["missing_payload", "modified_candidate", "missing_flag", "negative_slack", "missing_metric"],
)
def test_f09_invalid_worker_qualification_report(mutation):
    r = qualification_result()
    if mutation == "missing_payload":
        r["cdc_qualification"]["candidate"]["crossing_bit_counts"]["async_data"] = 31
    elif mutation == "modified_candidate":
        r["candidate_rtl_sha256"] = "b" * 64
    elif mutation == "missing_flag":
        r.pop("qualification_only")
    elif mutation == "negative_slack":
        r["metrics"]["async_req_max_delay_slack_ns"]["candidate"] = -1.0
    elif mutation == "missing_metric":
        r["metrics"].pop("src_hold_wns_ns")
    with pytest.raises(ValueError):
        validate(r, {})
