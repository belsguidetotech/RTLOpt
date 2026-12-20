"""Reconcile and report the frozen V1 cohort without modifying historical receipts.

Use grade for an audited cohort, optionally with an explicitly frozen EDA policy.
Use report to re-export an already audited grades.json. No inference or hosted
physical jobs are dispatched. Report placeholders are strings, never fake values.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COHORT = ROOT / "datasets/rtlrecipe_v1/closeout-cohort-20261220.json"
TASK_IDS = tuple(f"T{i:02}" for i in range(1, 15))
OUTCOMES = ("IMPROVEMENT", "TRADEOFF", "NO_GAIN", "REGRESSION", "NOT_MEASURED")
RECEIPT_STATUSES = {
    "PASS",
    "FAIL",
    "PROVED",
    "DISPROVED",
    "MEASURED",
    "PARTIAL",
    "UNVERIFIED",
    "TIMEOUT",
    "ERROR",
    "INCONCLUSIVE",
    "NOT_RUN",
    "NOT_MEASURED",
    "UNAVAILABLE",
    "INVALID",
    "NOT_APPLICABLE",
    "IMPROVEMENT",
    "TRADEOFF",
    "NO_GAIN",
    "REGRESSION",
    "SKIPPED",
    "REPEATED",
}
ISSUE_STATUSES = {
    "FAIL",
    "DISPROVED",
    "ERROR",
    "TIMEOUT",
    "INCONCLUSIVE",
    "NOT_RUN",
    "NOT_MEASURED",
    "PARTIAL",
    "UNAVAILABLE",
    "UNVERIFIED",
    "INVALID",
    "REGRESSION",
}
ABSENT = "NOT_RECORDED"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def dump(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, allow_nan=False)
        handle.write("\n")


def cell(value):
    """CSV export only; retain numeric zero and false as genuine evidence."""
    if value is None or value == "":
        return ABSENT
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, allow_nan=False) if value else "NONE_RECORDED"
    return value


def write_csv(path, fields, rows):
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: cell(row.get(key)) for key in fields})


def included(cohort):
    rows = cohort["designs"]
    ids = [r["design_id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate registry design")
    return {r["design_id"]: r for r in rows if r["closeout_admission"] == "INCLUDED"}


def preflight(cohort, active):
    """Resolve exact six historical roots and bind hashes before grading."""
    active = active.resolve(strict=True)
    lock = active / cohort["source_lock"]
    if sha(lock) != cohort["source_lock_sha256"]:
        raise ValueError("Frozen source lock differs")
    registry = {row["id"]: row for row in read(lock)["designs"]}
    if set(registry) != {row["design_id"] for row in cohort["designs"]}:
        raise ValueError("Closeout manifest does not cover the original registry")
    for row in cohort["designs"]:
        original = registry[row["design_id"]]
        if any(row[key] != original[key] for key in ("level", "domain", "source", "native_stages")):
            raise ValueError("Closeout manifest metadata differs from the original registry")
        if row["registry_admission"] != original["admission"]:
            raise ValueError("Closeout manifest admission differs from registry")
    expected = included(cohort)
    by_id = {}
    roots = []
    for name in cohort["cohort_roots"]:
        if Path(name).name != name:
            raise ValueError("Unsafe cohort root")
        root = (active / "experiments" / name).resolve(strict=True)
        if not root.is_relative_to(active / "experiments"):
            raise ValueError("Cohort root escapes historical experiments")
        roots.append(root)
        for path in sorted(root.glob("*/*/result.json")):
            if path.is_symlink() or path.resolve(strict=True) != path:
                raise ValueError(f"Unsafe campaign receipt: {path}")
            design_id = path.parent.parent.name
            row = expected.get(design_id)
            data = read(path)
            if (
                row is None
                or row["campaign_root"] != name
                or design_id in by_id
                or data["campaign_id"] != path.parent.name
                or data["campaign_status"] != "COMPLETE"
                or data["status"] != row["reported_verdict"]
            ):
                raise ValueError(f"Unexpected, duplicated or changed campaign: {path}")
            by_id[design_id] = {
                "campaign_id": data["campaign_id"],
                "result_sha256": sha(path),
            }
    if set(by_id) != set(expected):
        raise ValueError(f"Missing campaigns: {sorted(set(expected) - set(by_id))}")
    return roots, by_id


def rate(n, denominator):
    return {
        "numerator": n,
        "denominator": denominator,
        "percent": 100 * n / denominator if denominator else "NOT_APPLICABLE",
    }


def counts(values):
    return dict(sorted(Counter(values).items()))


def task_reason(task, attempt):
    if task.get("reason"):
        return task["reason"]
    if task["status"] == "NOT_RUN" and attempt.get("reason"):
        return attempt["reason"]
    return "Receipt contains no additional reason text"


def validate_grades(cohort, grades, binding=None):
    expected = included(cohort)
    if (
        grades["schema_version"] != "rtlrecipe.benchmark.cohort.v1"
        or grades["rejected"]
        or {t["id"] for t in grades["tasks"]} != set(TASK_IDS)
        or len(grades["tasks"]) != len(TASK_IDS)
    ):
        raise ValueError("Invalid, incomplete or rejected grading cohort")
    campaigns = grades["campaigns"]
    if len(campaigns) != len(expected) or {c["design_id"] for c in campaigns} != set(expected):
        raise ValueError("Graded design membership differs from frozen cohort")
    if len({c["campaign_id"] for c in campaigns}) != len(campaigns):
        raise ValueError("Duplicate campaign ID")
    for c in campaigns:
        did = c["design_id"]
        if (
            c["status"] != expected[did]["reported_verdict"]
            or c["campaign_status"] != "COMPLETE"
            or c["attempt_budget"] != cohort["expected_attempts_per_campaign"]
            or c["attempts_started"] != c["attempt_budget"]
            or len(c["attempts"]) != c["attempts_started"]
        ):
            raise ValueError(f"Changed status or incomplete attempt budget: {did}")
        if binding is not None:
            if any(c[k] != v for k, v in binding[did].items()):
                raise ValueError(f"Historical result hash/identity mismatch: {did}")
        if len({a["candidate_id"] for a in c["attempts"]}) != len(c["attempts"]):
            raise ValueError(f"Duplicate candidate identity: {did}")
        for a in c["attempts"]:
            if set(a["tasks"]) != set(TASK_IDS):
                raise ValueError(f"Missing or extra task: {did}/{a['candidate_id']}")
            for tid, t in a["tasks"].items():
                if t.get("status") not in RECEIPT_STATUSES:
                    raise ValueError(f"Invalid or empty task status: {did}/{tid}")
        if any(
            c["task_counts"][tid] != counts(a["tasks"][tid]["status"] for a in c["attempts"])
            for tid in TASK_IDS
        ):
            raise ValueError(f"Inconsistent task totals: {did}")
        measured = sum(a["tasks"]["T14"]["status"] in OUTCOMES[:-1] for a in c["attempts"])
        if measured != c["measured_candidates"] or bool(measured) != (
            c["status"] != "NOT_MEASURED"
        ):
            raise ValueError(f"Physical count/verdict mismatch: {did}")
    if grades["design_campaign_counts"] != counts(c["status"] for c in campaigns):
        raise ValueError("Campaign status counts differ")
    return sorted(campaigns, key=lambda c: c["design_id"])


def metrics(attempt):
    tasks = attempt["tasks"]
    m = []
    for tid, key, name in (
        ("T08", "metric", "mapped_standard_cell_area_um2"),
        ("T10", "area", "final_stdcell_area_um2"),
        ("T11", "metric", "estimated_power_mw"),
    ):
        if tasks[tid].get(key):
            m.append((tid, name, tasks[tid][key]))
    m.extend(("T09", name, metric) for name, metric in tasks["T09"].get("metrics", {}).items())
    return [(tid, name, metric) for tid, name, metric in m if metric["status"] == "COMPARABLE"]


def build_report(cohort, grades, binding=None):
    campaigns = validate_grades(cohort, grades, binding)
    expected = included(cohort)
    attempts = []
    task_rows = []
    failures = []
    design_rows = []
    ppa_rows = []
    transitions = []
    tcounts = defaultdict(Counter)
    tdesigns = defaultdict(set)
    stratified = defaultdict(Counter)
    for c in campaigns:
        did = c["design_id"]
        entry = expected[did]
        common = {
            "design_id": did,
            "campaign_id": c["campaign_id"],
            "runtime_revision": c["runtime_revision"],
            "level": entry["level"],
            "domain": entry["domain"],
        }
        for kind, key in (
            ("level", entry["level"]),
            ("domain", entry["domain"]),
            ("runtime_revision", c["runtime_revision"]),
        ):
            stratified[(kind, key)][c["status"]] += 1
        drow = {
            **common,
            "campaign_root": entry["campaign_root"],
            "campaign_status": c["campaign_status"],
            "verdict": c["status"],
            "attempt_budget": c["attempt_budget"],
            "attempts_started": c["attempts_started"],
            "measured_candidates": c["measured_candidates"],
            "independently_promoted_count": len(c["independently_promoted"]),
            "result_sha256": c["result_sha256"],
        }
        for tid in TASK_IDS:
            drow[tid] = c["task_counts"][tid]
        drow["dispositions"] = counts(a["disposition"] for a in c["attempts"])
        # Campaign wall time repeats per attempt: never sum it.
        drow["campaign_runtime_seconds"] = c["attempts"][0]["tasks"]["T13"].get("runtime_seconds")
        design_rows.append(drow)
        previous = None
        for i, a in enumerate(c["attempts"], 1):
            base = {
                **common,
                "attempt": i,
                "candidate_id": a["candidate_id"],
                "candidate_sha256": a["candidate_sha256"],
                "disposition": a["disposition"],
            }
            budget = a["tasks"]["T13"]
            attempts.append(
                {
                    **base,
                    "reason": a.get("reason"),
                    "learner_reflected": a["learner_reflected"],
                    **{
                        k: budget.get(k)
                        for k in (
                            "recorded_inference_calls",
                            "recorded_total_tokens",
                            "recorded_cost_usd",
                            "recorded_latency_seconds",
                            "resource_scope",
                        )
                    },
                }
            )
            for tid in TASK_IDS:
                t = a["tasks"][tid]
                status = t["status"]
                row = {
                    **base,
                    "task_id": tid,
                    "status": status,
                    "reason": task_reason(t, a),
                    "family": t["family"],
                    "task": t["task"],
                    "evidence_level": t.get("evidence_level"),
                    "measurement_policy_sha256": t.get("measurement_policy_sha256"),
                    "evidence_scope": t.get("evidence_scope"),
                    "tool": t.get("tool"),
                    "duration_seconds": t.get("duration_seconds"),
                }
                tcounts[tid][status] += 1
                tdesigns[(tid, status)].add(did)
                task_rows.append(row)
                if status in ISSUE_STATUSES:
                    classification = (
                        "REQUIREMENT_FAILURE"
                        if status in {"FAIL", "DISPROVED", "REGRESSION"}
                        else "TOOL_ERROR_OR_INCONCLUSIVE"
                        if status in {"ERROR", "TIMEOUT", "INCONCLUSIVE"}
                        else "EVIDENCE_LIMIT"
                    )
                    failures.append({**row, "classification": classification})
            if a["disposition"] != "EVALUATED":
                failures.append(
                    {
                        **base,
                        "task_id": "ATTEMPT_DISPOSITION",
                        "status": a["disposition"],
                        "reason": a.get("reason"),
                        "classification": "ATTEMPT_DISPOSITION",
                    }
                )
            for tid, name, metric in metrics(a):
                ppa_rows.append(
                    {
                        **base,
                        "task_id": tid,
                        "metric": name,
                        "status": metric["status"],
                        "unit": metric["unit"],
                        "endpoint": metric.get("endpoint"),
                        "method": metric.get("method"),
                        "baseline": metric["baseline"],
                        "candidate": metric["candidate"],
                        "absolute_change": metric.get("absolute_change"),
                        "relative_change_pct": metric.get("relative_change_pct"),
                        "settings_sha256": metric.get("settings_sha256"),
                        "liberty_sha256": metric.get("liberty_sha256"),
                        "worker_run_id": a["tasks"]["T14"].get("run_id") if tid != "T08" else None,
                    }
                )
            if previous is not None:
                for tid in ("T04", "T06", "T14"):
                    transitions.append(
                        {
                            **base,
                            "task_id": tid,
                            "previous_attempt": i - 1,
                            "from_status": previous["tasks"][tid]["status"],
                            "to_status": a["tasks"][tid]["status"],
                        }
                    )
            previous = a
    total = len(campaigns)
    verdicts = Counter(c["status"] for c in campaigns)
    measured = sum(c["measured_candidates"] > 0 for c in campaigns)
    task_summary = [
        {
            "task_id": tid,
            "status": status,
            "attempt_count": n,
            "designs_with_status": len(tdesigns[(tid, status)]),
        }
        for tid in TASK_IDS
        for status, n in sorted(tcounts[tid].items())
    ]
    summary = {
        "schema_version": "rtlrecipe.v1.closeout-summary.v1",
        "scope": "Audited historical cohort; worker PPA is not independent replay",
        "registered_designs": len(cohort["designs"]),
        "admission_counts": counts(r["closeout_admission"] for r in cohort["designs"]),
        "completed_campaigns": total,
        "attempts": len(attempts),
        "task_records": len(task_rows),
        "task_record_coverage": rate(len(task_rows), len(attempts) * len(TASK_IDS)),
        "campaign_verdicts": {key: verdicts[key] for key in OUTCOMES},
        "measured_campaigns": measured,
        "measured_candidates": sum(c["measured_candidates"] for c in campaigns),
        "improvement_rate_all": rate(verdicts["IMPROVEMENT"], total),
        "improvement_rate_measured": rate(verdicts["IMPROVEMENT"], measured),
        "independently_promoted_candidates": sum(
            len(c["independently_promoted"]) for c in campaigns
        ),
        "attempt_dispositions": counts(a["disposition"] for a in attempts),
        "task_status_counts": {tid: dict(sorted(tcounts[tid].items())) for tid in TASK_IDS},
        "stratified_verdicts": [
            {"stratum": k[0], "value": k[1], **dict(v)} for k, v in sorted(stratified.items())
        ],
        "supplemental_measurement_policy_sha256": grades.get(
            "supplemental_measurement_policy_sha256", ABSENT
        ),
        "limitations": [
            "Status-record completeness is not measurement or correctness completeness.",
            "T05/T12 and other absent numeric evidence must remain unavailable or partial.",
            "Runtime revisions are stratified; no causal ablation inference from historical trajectories.",
            "Counts of design-with-status may overlap across task statuses.",
        ],
    }
    return summary, design_rows, attempts, task_rows, task_summary, failures, ppa_rows, transitions


def export(cohort, grades, out, binding, grades_path):
    summary, designs, attempts, tasks, task_summary, failures, ppa, transitions = build_report(
        cohort, grades, binding
    )
    out.mkdir(parents=True, exist_ok=False)
    summary["grades_sha256"] = sha(grades_path)
    dump(out / "cohort_summary.json", summary)
    dump(out / "dataset_manifest.json", cohort)
    common = ["design_id", "campaign_id", "runtime_revision", "level", "domain"]
    base = common + ["attempt", "candidate_id", "candidate_sha256", "disposition"]
    write_csv(
        out / "design_summary.csv",
        common
        + [
            "campaign_root",
            "campaign_status",
            "verdict",
            "attempt_budget",
            "attempts_started",
            "measured_candidates",
            "independently_promoted_count",
            "result_sha256",
            "dispositions",
            "campaign_runtime_seconds",
            *TASK_IDS,
        ],
        designs,
    )
    write_csv(
        out / "attempt_summary.csv",
        base
        + [
            "reason",
            "learner_reflected",
            "recorded_inference_calls",
            "recorded_total_tokens",
            "recorded_cost_usd",
            "recorded_latency_seconds",
            "resource_scope",
        ],
        attempts,
    )
    write_csv(
        out / "attempt_grades.csv",
        base
        + [
            "task_id",
            "family",
            "task",
            "status",
            "reason",
            "evidence_level",
            "measurement_policy_sha256",
            "evidence_scope",
            "tool",
            "duration_seconds",
        ],
        tasks,
    )
    write_csv(
        out / "task_summary.csv",
        ["task_id", "status", "attempt_count", "designs_with_status"],
        task_summary,
    )
    write_csv(
        out / "failure_analysis.csv",
        base + ["task_id", "status", "classification", "reason"],
        failures,
    )
    write_csv(
        out / "ppa_comparison.csv",
        base
        + [
            "task_id",
            "metric",
            "status",
            "unit",
            "endpoint",
            "method",
            "baseline",
            "candidate",
            "absolute_change",
            "relative_change_pct",
            "settings_sha256",
            "liberty_sha256",
            "worker_run_id",
        ],
        ppa,
    )
    write_csv(
        out / "trajectory_transitions.csv",
        base + ["task_id", "previous_attempt", "from_status", "to_status"],
        transitions,
    )
    lines = [
        "# RTLRecipe V1 audited closeout results",
        "",
        f"Registered designs: **{summary['registered_designs']}**; completed campaigns: **{summary['completed_campaigns']}**.",
        f"Audited attempts: **{summary['attempts']}**; explicit task records: **{summary['task_records']}**.",
        f"Measured candidate comparisons: **{summary['measured_candidates']}**; measured campaigns: **{summary['measured_campaigns']}**.",
        f"Independently promoted candidates: **{summary['independently_promoted_candidates']}**.",
        "",
        "| Campaign verdict | Count |",
        "|---|---:|",
        *[f"| {k} | {v} |" for k, v in summary["campaign_verdicts"].items()],
        "",
        "## Task-level status counts",
        "",
        "| Task | Recorded statuses |",
        "|---|---|",
        *[
            f"| {tid} | " + ", ".join(f"{s}: {n}" for s, n in statuses.items()) + " |"
            for tid, statuses in summary["task_status_counts"].items()
        ],
        "",
        "## Limitations",
        "",
        *["- " + t for t in summary["limitations"]],
        "",
        "All CSV placeholders denote unavailable receipt fields; numeric zero remains numeric zero.",
    ]
    (out / "research_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["grade", "report"])
    p.add_argument("--cohort", type=Path, default=COHORT)
    p.add_argument(
        "--active", type=Path, required=True, help="Original historical campaign checkout"
    )
    p.add_argument("--output-dir", type=Path, required=True, help="Fresh local directory")
    p.add_argument("--measurement-policy", type=Path)
    p.add_argument("--grades", type=Path, help="Existing grades.json for report")
    args = p.parse_args()
    cohort = read(args.cohort)
    roots, binding = preflight(cohort, args.active)
    out = args.output_dir.resolve()
    if any(out.is_relative_to(root) for root in roots):
        p.error("Output must be outside historical campaigns")
    if args.command == "grade":
        if args.grades:
            p.error("--grades is only for report")
        out.mkdir(parents=True, exist_ok=False)
        grades_path = out / "grades.json"
        cmd = [
            sys.executable,
            "-m",
            "scripts.benchmark.grade",
            "--repo",
            str(args.active.resolve()),
            "--expected-campaigns",
            str(len(binding)),
            "--output",
            str(grades_path),
        ]
        for root in roots:
            cmd.extend(["--campaign-root", str(root)])
        if args.measurement_policy:
            cmd.extend(
                [
                    "--measurement-policy",
                    str(args.measurement_policy.resolve(strict=True)),
                    "--measurement-dir",
                    str(out / "supplements"),
                ]
            )
        subprocess.run(cmd, cwd=ROOT, check=True)
        # Validate that the originals did not change during evaluation.
        _, after = preflight(cohort, args.active)
        if after != binding:
            raise ValueError("Historical results changed during grading")
        result_dir = out / "reports"
    else:
        if not args.grades or args.measurement_policy:
            p.error("report requires --grades, not --measurement-policy")
        grades_path = args.grades.resolve(strict=True)
        result_dir = out
    summary = export(cohort, read(grades_path), result_dir, binding, grades_path)
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
