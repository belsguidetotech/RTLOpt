"""Parse and validate physical OpenROAD artifacts for sequential and combinational RTL.

Legacy single_clock semantics are preserved. combinational_io is evaluated with
an explicit virtual-clock I/O setup budget; sequential Fmax and hold WNS are
not reported for a design with no register clock sinks.
"""

import json
import math
import re
from pathlib import Path
from typing import Any

from rtlbaseline.backends.base import sha256_file
from rtlbaseline.backends.cdc_physical import MULTI_CLOCK, parse_timing, validate_final_sdc
from rtlbaseline.backends.physical_profiles import (
    COMBINATIONAL_IO,
    SINGLE_CLOCK,
)


def _read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return data


def _number(data: dict[str, Any], key: str) -> float:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Invalid or missing OpenROAD metric: {key}")
    return float(value)


def _count(data: dict[str, Any], key: str) -> int:
    value = _number(data, key)
    if value < 0 or not value.is_integer():
        raise ValueError(f"Invalid OpenROAD count: {key}")
    return int(value)


def _evidence(path: Path) -> dict[str, str]:
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"Missing or empty OpenROAD artifact: {path}")
    return {"path": str(path), "sha256": sha256_file(path)}


def parse_openroad_artifact(
    artifact_dir: str | Path,
    *,
    top_module: str,
    design_nickname: str,
    platform: str = "sky130hd",
    flow_variant: str = "base",
    run_id: str | None = None,
    source_commit_sha: str | None = None,
    container_image: str | None = None,
    physical_profile: str = SINGLE_CLOCK,
) -> dict[str, Any]:
    """Extract post-route metrics, checking timing, DRC, final LEC and layout.

    A purely combinational circuit is not assigned fabricated hold WNS or Fmax.
    Its setup WNS is the actual *constrained virtual I/O* slack, not an intrinsic
    operating frequency; power is an estimate using ORFS default activity.
    """
    if physical_profile not in (SINGLE_CLOCK, COMBINATIONAL_IO, MULTI_CLOCK):
        raise ValueError(f"Unsupported physical profile: {physical_profile}")
    root = Path(artifact_dir).resolve(strict=True)
    relative = Path(platform) / design_nickname / flow_variant
    logs = root / "logs" / relative
    reports = root / "reports" / relative
    results = root / "results" / relative

    synthesis_path = logs / "1_synth.json"
    final_path = logs / "6_report.json"
    routing_path = logs / "5_2_route.json"
    lec_path = logs / "6_final_lec_check.log"
    timing_path = reports / "6_finish.rpt"
    gds_path = results / "6_final.gds"
    netlist_path = results / "6_final.v"
    sdc_path = results / "6_final.sdc"

    synthesis = _read_json(synthesis_path)
    final = _read_json(final_path)
    routing = _read_json(routing_path)
    evidence = {
        "synthesis": _evidence(synthesis_path),
        "final_metrics": _evidence(final_path),
        "routing_metrics": _evidence(routing_path),
        "final_lec": _evidence(lec_path),
        "timing": _evidence(timing_path),
        "final_gds": _evidence(gds_path),
        "final_netlist": _evidence(netlist_path),
        "final_sdc": _evidence(sdc_path),
    }

    netlist = netlist_path.read_text(encoding="utf-8", errors="replace")
    if not re.search(rf"\bmodule\s+\\?{re.escape(top_module)}\b", netlist):
        raise ValueError(f"Final netlist is not for {top_module}")

    lec_text = lec_path.read_text(encoding="utf-8", errors="replace")
    lec_passed = "SAT solver finished: UNSAT" in lec_text and "Circuits are IDENTICAL" in lec_text

    sdc_text = sdc_path.read_text(encoding="utf-8", errors="replace")
    clock_match = re.search(r"create_clock\b[^\n]*-period\s+([0-9]+(?:\.[0-9]+)?)", sdc_text)
    if clock_match is None:
        raise ValueError("No clock period in final SDC")
    clock_period_ns = float(clock_match.group(1))
    cdc = None
    if physical_profile == MULTI_CLOCK:
        periods = validate_final_sdc(sdc_text)
        clock_period_ns = min(periods.values())  # legacy scalar is the minimum, not Fmax
        cdc_path = reports / "rtlrecipe_cdc_sta.tsv"
        evidence["cdc_sta"] = _evidence(cdc_path)
        evidence["final_spef"] = _evidence(results / "6_final.spef")
        cdc = parse_timing(cdc_path)

    timing_text = timing_path.read_text(encoding="utf-8", errors="replace")
    delay_match = re.search(
        r"(?m)^finish critical path delay\s*\n-+\s*\n\s*([0-9]+(?:\.[0-9]+)?)\s*$",
        timing_text,
    )
    critical_path_delay_ns = float(delay_match.group(1)) if delay_match is not None else None

    synthesis_area = _number(synthesis, "synth__design__instance__area__stdcell")
    final_area = _number(final, "finish__design__instance__area__stdcell")
    power_w = _number(final, "finish__power__total")
    if synthesis_area <= 0 or final_area <= 0 or power_w < 0:
        raise ValueError("Invalid physical PPA values")

    setup_wns_ns = _number(final, "finish__timing__setup__ws")
    if physical_profile == SINGLE_CLOCK:
        fmax_hz = _number(final, "finish__timing__fmax")
        hold_wns_ns = _number(final, "finish__timing__hold__ws")
        if fmax_hz <= 0:
            raise ValueError("Sequential design has invalid Fmax")
    else:
        fmax_hz = None
        hold_wns_ns = _number(final, "finish__timing__hold__ws") if cdc else None
    setup_violations = _count(final, "finish__timing__drv__setup_violation_count")
    hold_violations = _count(final, "finish__timing__drv__hold_violation_count")
    drc_violations = _count(routing, "detailedroute__route__drc_errors")
    antenna_nets = _count(routing, "detailedroute__antenna__violating__nets")
    antenna_pins = _count(routing, "detailedroute__antenna__violating__pins")
    flow_errors = _count(final, "finish__flow__errors__count")

    passed = (
        setup_wns_ns >= 0
        and (hold_wns_ns is None or hold_wns_ns >= 0)
        and setup_violations == 0
        and hold_violations == 0
        and drc_violations == 0
        and antenna_nets == 0
        and antenna_pins == 0
        and flow_errors == 0
        and lec_passed
        and (cdc is None or cdc["status"] == "PASS")
    )

    return {
        "physical_ppa": {
            "status": "PASS" if passed else "FAIL",
            "physical_profile": physical_profile,
            "platform": platform,
            "flow_variant": flow_variant,
            "design_name": top_module,
            "clock_period_ns": clock_period_ns,
            **({"cdc_qualification": cdc, **cdc["metrics"]} if cdc else {}),
            "synthesis_cell_area_um2": synthesis_area,
            "synthesis_cell_count": _count(synthesis, "synth__design__instance__count__stdcell"),
            "placed_cell_area_um2": final_area,
            "final_stdcell_area_um2": final_area,
            "final_stdcell_count": _count(final, "finish__design__instance__count__stdcell"),
            "tap_cell_count": _count(final, "finish__design__instance__count__class:tap_cell"),
            "fill_cell_count": _count(final, "finish__design__instance__count__class:fill_cell"),
            "routed_core_area_um2": _number(final, "finish__design__core__area"),
            "die_area_um2": _number(final, "finish__design__die__area"),
            "utilization": _number(final, "finish__design__instance__utilization__stdcell"),
            "critical_path_delay_ns": critical_path_delay_ns,
            "minimum_clock_period_ns": (1e9 / fmax_hz if fmax_hz is not None else None),
            "setup_wns_ns": setup_wns_ns,
            "hold_wns_ns": hold_wns_ns,
            "estimated_fmax_mhz": (fmax_hz / 1e6 if fmax_hz is not None else None),
            "setup_violations": setup_violations,
            "hold_violations": hold_violations,
            "detailed_route_drc_violations": drc_violations,
            "antenna_net_violations": antenna_nets,
            "antenna_pin_violations": antenna_pins,
            "implementation_equivalence": {
                "status": "PASS" if lec_passed else "FAIL",
                "scope": "Final implementation equivalence, not RTL specification proof",
                "evidence": evidence["final_lec"],
            },
            "evidence": evidence,
        },
        "power": {
            "status": "ESTIMATED",
            "method": "OpenROAD default activity assumptions; no VCD/SAIF",
            "activity_annotated": False,
            "power_mw": power_w * 1000,
            "internal_power_mw": _number(final, "finish__power__internal__total") * 1000,
            "switching_power_mw": _number(final, "finish__power__switching__total") * 1000,
            "leakage_power_mw": _number(final, "finish__power__leakage__total") * 1000,
        },
        "reproducibility": {
            "github_actions_run_id": run_id,
            "github_actions_commit_sha": source_commit_sha,
            "openroad_container_image": container_image,
            "artifact_directory": str(root),
        },
    }
