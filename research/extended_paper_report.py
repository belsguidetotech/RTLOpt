"""Evidence-bound 32-case, four-design mutation audit table and SVG chart.

This extends the separate frozen eight-case dataset; it is not an LLM
optimization cohort or evidence that all fourteen verification checks ran.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from research.offline_paper_report import _bar_svg, _csv, _latex


def export(source: Path, output: Path) -> dict:
    if source.is_symlink() or not source.is_file():
        raise ValueError("Missing or symlinked extended EQY JSON")
    payload = json.loads(source.read_text(encoding="utf-8"))
    if (
        payload.get("kind") != "RTLRECIPE_OFFLINE_VERIFICATION_EXPERIMENT"
        or payload.get("cohort") != "extended_32_four_design"
    ):
        raise ValueError("Unexpected extended verification cohort")
    records = payload["records"]
    faulty = [r for r in records if r["known_faulty"]]
    controls = [r for r in records if not r["known_faulty"]]
    if (
        len(records) != 32
        or len(faulty) != 30
        or len(controls) != 2
        or len({r["case_id"] for r in records}) != 32
        or len({r["candidate_sha256"] for r in records}) != 32
        or len({r["design_id"] for r in records}) != 4
    ):
        raise ValueError("Expected 30 unique mutations, two controls and four designs")
    for row in records:
        if len(row["checks"]) != 14:
            raise ValueError("Missing authoritative 14-check taxonomy")
        formal = row["checks"]["T4.C6"]
        if formal["status"] == "FAIL":
            retained = {p["sha256"] for p in row.get("evidence", [])}
            witnesses = formal.get("counterexample_artifacts", [])
            if not witnesses or any(w["sha256"] not in retained for w in witnesses):
                raise ValueError("Formal failure is missing its SHA-bound SAT witness")
    output.mkdir(parents=True, exist_ok=False)
    details = []
    per_design = defaultdict(list)
    for row in records:
        per_design[row["design_id"]].append(row)
        details.append(
            {
                "case_id": row["case_id"],
                "design_id": row["design_id"],
                "known_faulty": row["known_faulty"],
                "weak_simulation_accepted": row["weak_accepted"],
                "formal_eqy_status": row["checks"]["T4.C6"]["status"],
                "formal_sat_witnesses": len(
                    row["checks"]["T4.C6"].get("counterexample_artifacts", [])
                ),
                "detected_by_executed_checks": row["observed_authoritative_check_detected_fault"],
                "full_14_check_suite_executed": row["full_gate_executed"],
                "unavailable_checks": sum(
                    c["status"] == "UNAVAILABLE" for c in row["checks"].values()
                ),
            }
        )
    fields = list(details[0])
    _csv(output / "table4c_extended_32_cases.csv", details, fields)
    _latex(output / "table4c_extended_32_cases.tex", details, fields)
    summary_rows = []
    for design_id, group in sorted(per_design.items()):
        bad = [row for row in group if row["known_faulty"]]
        summary_rows.append(
            {
                "design": design_id,
                "cases": len(group),
                "faults": len(bad),
                "weak_detected": sum(not r["weak_accepted"] for r in bad),
                "eqy_sat_witnesses": sum(
                    r["checks"]["T4.C6"]["status"] == "FAIL" for r in bad
                ),
                "all_executed_detected": sum(
                    r["observed_authoritative_check_detected_fault"] for r in bad
                ),
                "formally_proven_controls": sum(
                    r["checks"]["T4.C6"]["status"] == "PASS"
                    for r in group
                    if not r["known_faulty"]
                ),
                "complete_14check": all(r["full_gate_executed"] for r in group),
            }
        )
    summary_fields = list(summary_rows[0])
    _csv(output / "table4d_extended_by_design.csv", summary_rows, summary_fields)
    _latex(output / "table4d_extended_by_design.tex", summary_rows, summary_fields)
    weak = sum(not r["weak_accepted"] for r in faulty)
    eqy = sum(r["checks"]["T4.C6"]["status"] == "FAIL" for r in faulty)
    observed = sum(r["observed_authoritative_check_detected_fault"] for r in faulty)
    (output / "figure4c_extended_32case.svg").write_text(
        _bar_svg(
            "Extended RTL verification: 32 independent fault/control cases",
            "Thirty planned RTL mutations and two reference-preserving controls across four designs",
            [
                ("Compile + frozen simulation", weak, f"{weak}/30"),
                ("EQY concrete SAT witnesses", eqy, f"{eqy}/30"),
                ("Detected by any executed check", observed, f"{observed}/30"),
            ],
            30,
            footnote="The 14-check suite is incomplete; counts include no unexecuted physical/energy results.",
        ),
        encoding="utf-8",
    )
    outcome = {
        "kind": "OFFLINE_EXTENDED_32_VERIFICATION_AUDIT",
        "cases": len(records),
        "faulty_cases": len(faulty),
        "controls": len(controls),
        "weak_detected_faults": weak,
        "eqy_sat_counterexample_faults": eqy,
        "detected_by_any_executed_check": observed,
        "formal_proved_control_cases": sum(
            r["checks"]["T4.C6"]["status"] == "PASS" for r in controls
        ),
        "full_14_check_suite_complete": all(r["full_gate_executed"] for r in records),
        "input_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "independent_agent_optimization_trials": 0,
        "power_or_energy_claims": None,
    }
    (output / "extended_verification_audit.json").write_text(
        json.dumps(outcome, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    (output / "extended_verification_report.md").write_text(
        "# RTLRecipe extended 32-case verification\n\n"
        f"**Measured:** {len(faulty)} mutations + {len(controls)} controls, "
        f"four designs. Frozen compilation/simulation detected {weak}/{len(faulty)} "
        f"faults; executed checks detected {observed}/{len(faulty)}; "
        f"EQY retained SAT witnesses for {eqy}/{len(faulty)}. "
        "Unavailable checks are never counted as fault detections.\n\n"
        "**Not measured:** full 14-check verification, activity-based energy "
        "and independently replicated Sonnet/GLM optimization success.\n",
        encoding="utf-8",
    )
    return outcome


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(export(args.source, args.output), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
