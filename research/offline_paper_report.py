"""Source-bound offline RTLRecipe paper supplement (no invented live outcomes).

Joins three independently uploaded GitHub Action artifacts:
- real local Icarus/Yosys recovery with injected restart boundaries;
- pinned-EQY mutation verification with auditable SAT traces;
- three historic formally gated, paired ORFS measurements.
This module does not count those results as independent Sonnet/GLM optimization trials.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path
from xml.sax.saxutils import escape


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path) -> dict:
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Missing or unsafe paper source: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Expected evidence JSON object")
    return value


def _csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _latex(path: Path, rows: list[dict], fields: list[str]) -> None:
    def tex(value: object) -> str:
        return (
            str(value)
            .replace("\\", r"\textbackslash{}")
            .replace("_", r"\_")
            .replace("%", r"\%")
            .replace("&", r"\&")
        )

    spec = "l" + "r" * (len(fields) - 1)
    lines = [
        rf"\begin{{tabular}}{{{spec}}}",
        r"\hline",
        " & ".join(tex(f) for f in fields) + r" \\",
        r"\hline",
    ]
    lines.extend(" & ".join(tex(r.get(f, "")) for f in fields) + r" \\" for r in rows)
    lines += [r"\hline", r"\end{tabular}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _bar_svg(
    title: str,
    subtitle: str,
    entries: list[tuple[str, float, str]],
    maximum: float,
    *,
    footnote: str,
) -> str:
    if maximum <= 0:
        raise ValueError("Chart axis maximum must be positive")
    height = 150 + 70 * len(entries)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="{height}" viewBox="0 0 900 {height}">',
        '<rect width="100%" height="100%" fill="#fff"/>',
        f'<text x="24" y="35" font-family="Arial" font-size="20" fill="#142a42">{escape(title)}</text>',
        f'<text x="24" y="57" font-family="Arial" font-size="12" fill="#56677a">{escape(subtitle)}</text>',
    ]
    for i, (name, value, label) in enumerate(entries):
        if value < 0 or value > maximum:
            raise ValueError("Chart value is outside declared axis")
        y = 96 + 70 * i
        width = 350 * value / maximum
        out.extend(
            [
                f'<text x="24" y="{y}" font-family="Arial" font-size="13" fill="#142a42">{escape(name)}</text>',
                f'<rect x="275" y="{y - 16}" width="{width:.2f}" height="24" rx="3" fill="#296b91"/>',
                f'<text x="890" y="{y}" font-family="Arial" font-size="13" text-anchor="end" fill="#142a42">{escape(label)}</text>',
            ]
        )
    out.append(
        f'<text x="24" y="{height - 25}" font-family="Arial" font-size="11" fill="#56677a">{escape(footnote)}</text>'
    )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def export(*, recovery: Path, formal: Path, historical: Path, output: Path) -> dict:
    rfile = recovery / "real-recovery/raw_recovery.json"
    ffile = formal / "verification/verification.json"
    hfile = historical / "historical_paired_ppa.json"
    recover = _json(rfile)
    verification = _json(ffile)
    cases = _json(hfile)
    if recover.get("kind") != "REAL_LOCAL_EDA_WITH_INJECTED_RESTART":
        raise ValueError("Recovery source is not measured local EDA")
    if verification.get("kind") != "RTLRECIPE_OFFLINE_VERIFICATION_EXPERIMENT":
        raise ValueError("Formal source does not identify authoritative mutation experiment")
    if cases.get("kind") != "HISTORICAL_VERIFIED_PHYSICAL_CASE_STUDIES_NOT_INDEPENDENT_TRIALS":
        raise ValueError("Historical PPA source is not the audited case-study cohort")
    attempts = recover["records"]
    formal_rows = verification["records"]
    historic = cases["rows"]
    if (
        len(attempts) != 30
        or len({(a["fault"], a["strategy"], a["repetition"]) for a in attempts}) != 30
    ):
        raise ValueError("Expected thirty unique real local recovery executions")
    if len(formal_rows) != 8 or len({c["case_id"] for c in formal_rows}) != 8:
        raise ValueError("Expected eight unique preregistered mutation cases")
    if len(historic) != 3 or len({p["run_id"] for p in historic}) != 3:
        raise ValueError("Expected three distinct historical physical pairs")
    if not all(
        row["formal_and_local_status"] == "PASS" and row["physical_status"] == "PASS"
        for row in historic
    ):
        raise ValueError("Unverified historical physical result is not eligible")
    for row in formal_rows:
        if row["checks"]["T4.C6"]["status"] == "FAIL":
            witnesses = row["checks"]["T4.C6"].get("counterexample_artifacts", [])
            if not witnesses:
                raise ValueError("Formal failure without authoritative SAT witness")
            # Hash only artifacts explicitly retained in the archive by the experiment.
            indexed = {p["sha256"] for p in row["evidence"]}
            if not all(w["sha256"] in indexed for w in witnesses):
                raise ValueError("Formal SAT witness not preserved in archived evidence")
    output.mkdir(parents=True, exist_ok=False)
    artifacts = output / "figures"
    artifacts.mkdir()
    recovery_table = []
    for fault in sorted({r["fault"] for r in attempts}):
        for strategy in ("stateful", "stateless"):
            group = [r for r in attempts if r["fault"] == fault and r["strategy"] == strategy]
            if len(group) != 3:
                raise ValueError("Missing repeated recovery run")
            recovery_table.append(
                {
                    "fault": fault,
                    "strategy": strategy,
                    "runs": len(group),
                    "actual_eda_commands": sum(r["actual_eda_commands"] for r in group),
                    "repeated_eda_commands": sum(
                        r["duplicated_actual_eda_commands"] for r in group
                    ),
                    "safe_evidence_blocks": sum(r["safety_block"] for r in group),
                    "eda_failures": sum(r["status"] == "EDA_FAILURE" for r in group),
                }
            )
    fields_r = list(recovery_table[0])
    _csv(output / "table3b_real_eda_recovery.csv", recovery_table, fields_r)
    _latex(output / "table3b_real_eda_recovery.tex", recovery_table, fields_r)
    check_ids = sorted(formal_rows[0]["checks"])
    formal_table = [
        {
            "case_id": r["case_id"],
            "known_faulty": r["known_faulty"],
            "weak_accepted": r["weak_accepted"],
            "formal_status": r["checks"]["T4.C6"]["status"],
            "formal_tool_status": r["checks"]["T4.C6"].get("tool_status"),
            "sat_counterexamples": len(r["checks"]["T4.C6"].get("counterexample_artifacts", [])),
            "executed_check_fails": sum(r["checks"][c]["status"] == "FAIL" for c in check_ids),
            "missing_or_unavailable_checks": sum(
                r["checks"][c]["status"] in ("NOT_RUN", "UNAVAILABLE") for c in check_ids
            ),
            "full_suite_accepted": r["full_accepted"],
        }
        for r in formal_rows
    ]
    fields_f = list(formal_table[0])
    _csv(output / "table4b_formal_fault_matrix.csv", formal_table, fields_f)
    _latex(output / "table4b_formal_fault_matrix.tex", formal_table, fields_f)
    check_table = []
    for name, counts in sorted(verification["summary"]["coverage"].items()):
        check_table.append({"check": name, **counts})
    _csv(output / "table4_formal_14check_coverage.csv", check_table, list(check_table[0]))
    _latex(output / "table4_formal_14check_coverage.tex", check_table, list(check_table[0]))
    faulty = [r for r in formal_rows if r["known_faulty"]]
    n = len(faulty)
    weak_detect = sum(not r["weak_accepted"] for r in faulty)
    observed_detect = sum(r["observed_authoritative_check_detected_fault"] for r in faulty)
    formal_conclusive = sum(r["checks"]["T4.C6"]["status"] == "FAIL" for r in faulty)
    duplicates = {
        s: sum(r["duplicated_actual_eda_commands"] for r in attempts if r["strategy"] == s)
        for s in ("stateful", "stateless")
    }
    blocks = {
        s: sum(r["safety_block"] for r in attempts if r["strategy"] == s)
        for s in ("stateful", "stateless")
    }
    (artifacts / "figure3b_real_local_eda_replay.svg").write_text(
        _bar_svg(
            "Restart cost: real local EDA invocations",
            "Five injected restart/evidence scenarios, three repeats each; 30 Icarus/Yosys workflows",
            [
                (
                    "Stateful resume",
                    duplicates["stateful"],
                    str(duplicates["stateful"]) + " duplicate commands",
                ),
                (
                    "Stateless replay",
                    duplicates["stateless"],
                    str(duplicates["stateless"]) + " duplicate commands",
                ),
            ],
            max(1, max(duplicates.values())),
            footnote=f"Stateful blocks {blocks['stateful']} invalid-evidence reuses; this is not remote ORFS recovery.",
        ),
        encoding="utf-8",
    )
    (artifacts / "figure4b_mutation_detection.svg").write_text(
        _bar_svg(
            "Fault detection in the eight-case RTL mutation study",
            "Known faulty RTL cases: weak screening vs executed additional checks",
            [
                ("Compile + frozen simulation", weak_detect, f"{weak_detect}/{n} faults"),
                (
                    "All executed, evidenced checks",
                    observed_detect,
                    f"{observed_detect}/{n} faults",
                ),
                ("EQY counterexample alone", formal_conclusive, f"{formal_conclusive}/{n} faults"),
            ],
            max(1, n),
            footnote="Missing formal/physical/energy checks are not counted as successes or detected faults.",
        ),
        encoding="utf-8",
    )
    historic_csv = historical / "historical_paired_ppa.csv"
    historic_svg = historical / "figure_historical_paired_ppa.svg"
    if not historic_csv.is_file() or not historic_svg.is_file():
        raise ValueError("Historical audited CSV and vector figure not retained")
    shutil.copyfile(historic_csv, output / "table_case_studies_paired_ppa.csv")
    shutil.copyfile(historic_svg, artifacts / "figure_historical_paired_ppa.svg")
    stats = {
        "kind": "RTLRECIPE_OFFLINE_PAPER_SUPPLEMENT_MEASURED_AND_AUDITED",
        "real_local_recovery_runs": len(attempts),
        "actual_repeated_eda_commands": duplicates,
        "evidence_integrity_safety_blocks": blocks,
        "verification_cases": len(formal_rows),
        "known_faulty_cases": n,
        "weak_screen_detection": weak_detect,
        "detected_by_any_executed_check": observed_detect,
        "proven_inequivalent_by_sat_witness": formal_conclusive,
        "formal_control_proofs": sum(
            r["checks"]["T4.C6"]["status"] == "PASS" for r in formal_rows if not r["known_faulty"]
        ),
        "full_14_check_suite_complete": all(r["full_gate_executed"] for r in formal_rows),
        "historical_verified_paired_ppa": len(historic),
        "independent_sonnet_glm_optimization_trials": 0,
        "independent_cross_design_trials": 0,
        "activity_based_energy_results": 0,
        "source_sha256": {
            "local_recovery": _sha(rfile),
            "eqy_verification": _sha(ffile),
            "historical_comparisons": _sha(hfile),
        },
    }
    (output / "offline_results_audit.json").write_text(
        json.dumps(stats, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
    )
    status = (
        "EQY false acceptance diagnosed"
        if formal_conclusive
        else "EQY evidence collected but no SAT witness fault counted"
    )
    lines = [
        "# RTLRecipe offline paper evidence audit",
        "",
        "This report is generated from three distinct GitHub Actions artifacts; it has no new model-generated PPA outcomes.",
        "",
        f"- **Local EDA recovery:** {len(attempts)} real-tool runs; stateful {duplicates['stateful']} vs stateless {duplicates['stateless']} duplicate commands; stateful safety blocks {blocks['stateful']}.",
        f"- **RTL mutation audit:** {n} faulty among {len(formal_rows)} cases; weak screening detected {weak_detect}/{n}, all executed checks detected {observed_detect}/{n}, and EQY retained {formal_conclusive} SAT counterexample-bearing formal mismatches.",
        f"- **Controls:** {stats['formal_control_proofs']} formally proven equivalent among {len(formal_rows) - n} control cases.",
        f"- **Formal interpretation:** {status}; a generic NOT_PROVEN without a verified SAT witness is inconclusive.",
        f"- **Complete fourteen-check suite:** {'yes' if stats['full_14_check_suite_complete'] else 'no: assertion/physical/energy gates remain unexecuted or unavailable'}.",
        f"- **Historical PPA:** {len(historic)} verified paired cases (MAC Pareto improvement; two ALU area/power vs timing tradeoffs). They are not independent agent ablation trials.",
        "- **Live Sonnet/GLM optimization A:** 0 executed trials; report Success@K as unavailable, not 0%.",
        "- **Live four-design generalization D:** 0 executed of 36 planned independent trials; report Success@K as unavailable, not 0%.",
        "- **Energy:** activity-based energy unavailable; estimated power is never treated as energy.",
        "",
        "## Paper-ready artifacts",
        "",
        "- table3b_real_eda_recovery.csv/.tex",
        "- table4b_formal_fault_matrix.csv/.tex",
        "- table4_formal_14check_coverage.csv/.tex",
        "- table_case_studies_paired_ppa.csv",
        "- figures/figure3b_real_local_eda_replay.svg",
        "- figures/figure4b_mutation_detection.svg",
        "- figures/figure_historical_paired_ppa.svg",
        "- offline_results_audit.json with source SHA-256",
    ]
    (output / "offline_paper_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return stats


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--recovery", type=Path, required=True)
    p.add_argument("--formal", type=Path, required=True)
    p.add_argument("--historical", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    print(
        json.dumps(
            export(
                recovery=args.recovery,
                formal=args.formal,
                historical=args.historical,
                output=args.output,
            ),
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
