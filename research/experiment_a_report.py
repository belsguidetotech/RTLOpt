"""Export Experiment A only from its frozen schedule and validated live receipts.

No inference or EDA is dispatched. Synthetic/historical evidence is refused.
Missing and blocked observations remain unavailable rather than failures.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from research.benchmark_harness import build_schedule
from research.dac_report import read_object, sha256, table, trial_summary, validate_completed_trial
from research.trial_executor import TrialStore, usage

PLAN = Path("configs/experiments/dac_sonnet_glm_counter12_pilot_v2.toml")
TABLE_FIELDS = [
    "arm",
    "planned_trials",
    "audited_completed_trials",
    "missing_trial_records",
    "blocked_not_executed",
    "other_incomplete_trials",
    "successes",
    "success_at_k",
    "accepted_candidates",
    "pareto_improvement_candidates",
    "physical_tradeoff_candidates",
    "model_calls",
    "total_tokens",
    "measured_cost_usd",
    "physical_scoring_runs",
    "area_median_relative_change_pct",
    "power_median_relative_change_pct",
    "status",
]
SUCCESS_FIELDS = [
    "arm",
    "k",
    "audited_completed_trials",
    "successes",
    "success_at_k",
    "observed_cumulative_model_calls",
    "observed_cumulative_tokens",
    "status",
]
TRAJECTORY_FIELDS = [
    "trial_id",
    "arm",
    "attempt",
    "candidate_sha256",
    "physical_run_id",
    "formal_status",
    "physical_selection",
    "metric",
    "baseline",
    "candidate",
    "relative_change_pct",
    "unit",
    "status",
]


def _prefix_usage(store: TrialStore, k: int) -> dict:
    """Budget through attempt k, including reflection preparing its successor."""
    prefix = object.__new__(TrialStore)
    prefix.task = store.task
    prefix.events = []
    for event in store.events:
        if event["event"] == "INTENT" and event["payload"].get("key") == f"{k + 1}:generate":
            break
        prefix.events.append(event)
    return usage(prefix)


def build(*, repo: Path, results: Path) -> dict:
    schedule_path = results / "manifests/pilot_schedule.json"
    schedule = read_object(schedule_path)
    expected = build_schedule(repo, repo / PLAN)
    if any(
        schedule.get(key) != expected.get(key)
        for key in (
            "kind",
            "experiment_id",
            "input_fingerprint_sha256",
            "immutable_inputs",
            "tasks",
        )
    ):
        raise ValueError("Results are not the frozen Experiment A cohort")
    tasks = {task["trial_id"]: task for task in schedule["tasks"]}
    paths = sorted((results / "trials").glob("*.json"))
    records = []
    seen = set()
    audited = {}
    for path in paths:
        record = read_object(path)
        identity = record.get("trial_id")
        task = tasks.get(identity)
        if identity in seen or task is None:
            raise ValueError("Duplicate or unscheduled Experiment A trial")
        seen.add(identity)
        if any(record.get(key) != value for key, value in task.items() if key != "status"):
            raise ValueError("Trial differs from frozen Experiment A task")
        if record.get("evidence_origin") != "NEW_PREREGISTERED_TRIAL":
            raise ValueError("Synthetic or historical evidence cannot enter Experiment A")
        if record.get("status") == "COMPLETED":
            validate_completed_trial(results, record, task, schedule["input_fingerprint_sha256"])
            if (
                record.get("confirmatory_eligible") is not True
                or record.get("budget_audited") is not True
                or record.get("feedback_lineage_audited") is not True
                or type(record.get("any_verified_ppa_improvement")) is not bool
            ):
                raise ValueError("Completed trial is not audited live evidence")
            audited[identity] = record
        records.append(record)

    summaries = {row["arm"]: row for row in trial_summary(records)}
    by_id = {row["trial_id"]: row for row in records}
    table_rows, success_rows, trajectories = [], [], []
    for identity, task in tasks.items():
        record = by_id.get(identity)
        row = summaries.get(task["arm"], {})
        table_rows.append(
            {
                **row,
                "arm": task["arm"],
                "planned_trials": 1,
                "audited_completed_trials": int(identity in audited),
                "missing_trial_records": int(record is None),
                "blocked_not_executed": int(
                    bool(record and record.get("status") == "BLOCKED_NOT_EXECUTED")
                ),
                "other_incomplete_trials": int(
                    bool(
                        record and record.get("status") not in {"BLOCKED_NOT_EXECUTED", "COMPLETED"}
                    )
                ),
                "status": "DESCRIPTIVE_PILOT_ONLY" if identity in audited else "UNAVAILABLE",
            }
        )
        store = (
            TrialStore(results, task, schedule["input_fingerprint_sha256"])
            if identity in audited
            else None
        )
        for k in (1, 2):
            observations = record["attempts"][:k] if identity in audited else []
            success = any(a.get("physical_selection") == "IMPROVEMENT" for a in observations)
            budget = _prefix_usage(store, k) if store is not None else {}
            success_rows.append(
                {
                    "arm": task["arm"],
                    "k": k,
                    "audited_completed_trials": int(identity in audited),
                    "successes": int(success) if observations else None,
                    "success_at_k": float(success) if observations else None,
                    "observed_cumulative_model_calls": budget.get("model_calls"),
                    "observed_cumulative_tokens": budget.get("total_tokens"),
                    "status": "DESCRIPTIVE_PILOT_ONLY" if observations else "UNAVAILABLE",
                }
            )
            if not observations:
                trajectories.append(
                    {
                        "trial_id": identity,
                        "arm": task["arm"],
                        "attempt": k,
                        "status": "UNAVAILABLE",
                    }
                )
                continue
            attempt = observations[-1]
            collected = attempt.get("collected_evidence", {})
            base = {
                "trial_id": identity,
                "arm": task["arm"],
                "attempt": k,
                "candidate_sha256": collected.get("candidate_sha256"),
                "physical_run_id": attempt.get("physical_run_id"),
                "formal_status": attempt.get("formal_status"),
                "physical_selection": attempt.get("physical_selection"),
            }
            metrics = collected.get("ppa_metrics", {})
            if not metrics:
                trajectories.append({**base, "status": "UNAVAILABLE"})
            for metric, values in sorted(metrics.items()):
                trajectories.append(
                    {**base, "metric": metric, **values, "status": "VERIFIED_PAIRED_POST_ROUTE"}
                )
    return {
        "kind": "EXPERIMENT_A_AUDITED_PILOT_EXPORT",
        "experiment_id": schedule["experiment_id"],
        "input_fingerprint_sha256": schedule["input_fingerprint_sha256"],
        "planned_trials": 3,
        "audited_completed_trials": len(audited),
        "table_ii": table_rows,
        "success_at_k": success_rows,
        "ppa_trajectories": trajectories,
        "energy_status": "UNAVAILABLE_NO_ACTIVITY_BASED_ENERGY",
        "budget_prefix_definition": "Through attempt k, including any reflection preparing the next attempt",
        "interpretation": "Three exploratory trial slots; no statistical superiority claim",
        "sources": [{"path": str(p), "sha256": sha256(p)} for p in (schedule_path, *paths)],
    }


def export(*, repo: Path, results: Path, output: Path) -> dict:
    report = build(repo=repo, results=results)
    output.mkdir(parents=True, exist_ok=False)
    table(output, "table2_optimization_ablation", report["table_ii"], TABLE_FIELDS)
    table(output, "success_at_k_budget", report["success_at_k"], SUCCESS_FIELDS)
    table(output, "candidate_ppa_trajectories", report["ppa_trajectories"], TRAJECTORY_FIELDS)
    (output / "experiment_a.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    (output / "summary.md").write_text(
        "# Experiment A — Counter12 pilot\n\n"
        f"Audited completed trials: {report['audited_completed_trials']}/3.\n\n"
        "Table II, Success@1/2 versus observed budget, and paired PPA trajectories "
        "derive only from validated preregistered trial ledgers. Missing or blocked "
        "results are unavailable, not optimization failures. This three-slot pilot "
        "does not establish statistical superiority. Energy is unavailable without "
        "activity-based power, a measured interval and operation count.\n"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    report = export(
        repo=args.repo.resolve(),
        results=args.results,
        output=args.output_dir or args.results / "experiment_a_export",
    )
    print(
        json.dumps(
            {"audited_completed_trials": report["audited_completed_trials"], "planned_trials": 3}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
