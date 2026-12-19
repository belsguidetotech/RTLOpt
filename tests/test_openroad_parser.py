"""Worker-side OpenROAD parser regression test."""

import json
from pathlib import Path


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _json_write(path: Path, data: dict) -> Path:
    return _write(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def test_real_openroad_parser_with_complete_synthetic_artifacts(tmp_path: Path):
    """Exercise the real parser using a minimal, synthetic ORFS report layout."""
    from rtlbaseline.backends.openroad import parse_openroad_artifact

    flow = tmp_path / "flow"
    before_after = {}
    for label, area in (("baseline", 100.0), ("candidate", 90.0)):
        nickname = "counter_12_" + label
        rel = Path("sky130hd") / nickname / "base"
        log = flow / "logs" / rel
        reports = flow / "reports" / rel
        results = flow / "results" / rel
        power = 0.001 if label == "baseline" else 0.0009
        _json_write(
            log / "1_synth.json",
            {
                "synth__design__instance__area__stdcell": area * 0.8,
                "synth__design__instance__count__stdcell": 12,
            },
        )
        _json_write(
            log / "6_report.json",
            {
                "finish__design__instance__area__stdcell": area,
                "finish__design__instance__count__stdcell": 70,
                "finish__design__instance__count__class:tap_cell": 1,
                "finish__design__instance__count__class:fill_cell": 2,
                "finish__design__core__area": 5000,
                "finish__design__die__area": 6000,
                "finish__design__instance__utilization__stdcell": 0.5,
                "finish__timing__fmax": 200000000,
                "finish__power__total": power,
                "finish__power__internal__total": power * 0.4,
                "finish__power__switching__total": power * 0.4,
                "finish__power__leakage__total": power * 0.2,
                "finish__timing__setup__ws": 1.0,
                "finish__timing__hold__ws": 0.1,
                "finish__timing__drv__setup_violation_count": 0,
                "finish__timing__drv__hold_violation_count": 0,
                "finish__flow__errors__count": 0,
            },
        )
        _json_write(
            log / "5_2_route.json",
            {
                "detailedroute__route__drc_errors": 0,
                "detailedroute__antenna__violating__nets": 0,
                "detailedroute__antenna__violating__pins": 0,
            },
        )
        _write(
            log / "6_final_lec_check.log", "SAT solver finished: UNSAT\nCircuits are IDENTICAL\n"
        )
        _write(reports / "6_finish.rpt", "finish critical path delay\n---\n4.1\n")
        _write(results / "6_final.gds", "fake-GDS-" + label)
        _write(results / "6_final.v", "module verified_counter_12(input clk); endmodule\n")
        _write(results / "6_final.sdc", "create_clock -period 10.0 [get_ports clk]\n")
        before_after[label] = parse_openroad_artifact(
            flow,
            top_module="verified_counter_12",
            design_nickname=nickname,
            run_id="12345",
            source_commit_sha="d" * 40,
            container_image="openroad/orfs@sha256:" + "b" * 64,
        )
        assert before_after[label]["physical_ppa"]["status"] == "PASS"
    before = before_after["baseline"]["physical_ppa"]["final_stdcell_area_um2"]
    after = before_after["candidate"]["physical_ppa"]["final_stdcell_area_um2"]
    assert before == 100.0
    assert after == 90.0
    assert 100 * (after - before) / before == -10.0
