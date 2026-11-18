"""Run the frozen Study D cohort one trial at a time on the pinned EDA runner.

Stop after the first un-auditable trial; do not silently replace failed samples.
Reusing the same design directory preserves its shared inference budget ledger.
"""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
import tomllib
from pathlib import Path

from research.design_spend_guard import DesignSpendGuard
from research.trial_executor import ExecutionError, freeze, projection, read, readiness
from research.trial_runtime import execute_trials

FIELDS = (
    "trial_id",
    "design_id",
    "arm",
    "seed_requested",
    "status",
    "confirmatory_eligible",
    "model_calls",
    "total_tokens",
    "measured_cost_usd",
    "physical_scoring_runs",
    "any_verified_ppa_improvement",
    "blockers",
)


def audited(row: dict) -> bool:
    """An HTTP 404 or empty completion must never count as usable data."""
    return (
        row.get("status") == "COMPLETED"
        and row.get("confirmatory_eligible") is True
        and row.get("model_usage_audited") is True
        and row.get("budget_audited") is True
        and type(row.get("model_calls")) is int
        and row["model_calls"] > 0
        and type(row.get("total_tokens")) is int
        and row["total_tokens"] > 0
        and type(row.get("measured_cost_usd")) in (int, float)
        and row.get("cost_basis") == "PROVIDER_REPORTED_USAGE_COST_USD"
    )


def _learner_called(row: dict) -> bool:
    learner = row.get("role_usage", {}).get("learner")
    return (
        isinstance(learner, dict)
        and type(learner.get("calls")) is int
        and learner["calls"] > 0
        and type(learner.get("tokens")) is int
        and learner["tokens"] > 0
    )


def report(output: Path, tasks: list[dict], guard: DesignSpendGuard) -> dict:
    rows = []
    evidence = []
    for task in tasks:
        path = output / "trials" / f"{task['trial_id']}.json"
        row = read(path) if path.exists() else {}
        evidence.append(row)
        fields = {key: task.get(key) for key in FIELDS}
        fields.update({key: row[key] for key in FIELDS if key in row})
        rows.append(fields)
    directory = output / "manifests"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "sequential_results.csv"
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=directory, delete=False
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        temporary = Path(stream.name)
    temporary.replace(path)
    completed = sum(audited(row) for row in evidence)
    summary = {
        "kind": "DAC_D_SEQUENTIAL_PROGRESS",
        "planned": len(tasks),
        "audited_completed": completed,
        "remaining": len(tasks) - completed,
        "reserved_or_reported_inference_usd": guard.committed(),
        "per_design_cap_usd": guard.cap_usd,
        "results_csv": str(path),
    }
    projection(directory / "sequential_progress.json", summary)
    return summary


def run(
    repo: Path,
    plan: Path,
    output: Path,
    resource_path: Path,
    design: str,
    *,
    max_trials: int = 9,
    canary_arm: str | None = None,
    require_physical_canary: bool = False,
    require_learner_canary: bool = False,
) -> dict:
    if max_trials not in (1, 9):
        raise ExecutionError("Sequential limit must be 1 (canary) or 9 (full design)")
    if canary_arm is not None and (
        max_trials != 1
        or canary_arm not in ("single_shot", "local_feedback", "physical_feedback")
    ):
        raise ExecutionError("A named canary arm requires exactly one trial")
    if (require_physical_canary or require_learner_canary) and max_trials != 1:
        raise ExecutionError("Canary stage checks require exactly one trial")
    resources = tomllib.loads(resource_path.read_text())
    approval = resources.get("authorization", {})
    if approval.get("budget_mode") != "per_design_guard":
        raise ExecutionError("Sequential live execution requires per_design_guard")
    schedule = freeze(repo, plan, output, resume=True)
    designs = schedule["immutable_inputs"]["benchmarks"]
    tasks = [task for task in schedule["tasks"] if task["design_id"] == design]
    if len(tasks) != 9 or len({task["trial_id"] for task in tasks}) != 9:
        raise ExecutionError("Expected exactly nine unique frozen trial IDs per design")
    if len(schedule["tasks"]) != 36:
        raise ExecutionError("Expected 36 preregistered trial identities")
    status = next(
        d for d in readiness(repo, schedule, resources)["designs"] if d["design_id"] == design
    )
    if status["blockers"]:
        raise ExecutionError(f"Design not ready: {status['blockers']}")
    guard = DesignSpendGuard(
        output,
        cap_usd=approval["max_inference_usd"] / len(designs),
        pricing=resources["pricing"],
    )
    selected_tasks = tasks[:max_trials]
    if canary_arm is not None:
        selected_tasks = [
            task
            for task in tasks
            if task["arm"] == canary_arm and task["seed_requested"] == 11
        ]
        if len(selected_tasks) != 1:
            raise ExecutionError("Selected canary arm/seed is missing or duplicated")
    for i, task in enumerate(selected_tasks, 1):
        trial_path = output / "trials" / f"{task['trial_id']}.json"
        prior = read(trial_path) if trial_path.exists() else {}
        # Resume successful trials from their verified receipts without paid repeats.
        if audited(prior):
            if require_physical_canary and not prior.get("physical_scoring_runs"):
                raise ExecutionError("Canary lacks paired PPA scoring; inspect the preserved trial")
            if require_learner_canary and not _learner_called(prior):
                raise ExecutionError("Canary lacks metered GLM Learner evidence")
            print(f"SKIP completed {i}/9 {design} {task['trial_id']}", flush=True)
            continue
        # Prior model calls or interrupted side effects are never blindly retried.
        if (
            prior.get("model_calls", 0)
            or (output / "raw/executor" / task["trial_id"] / "events.jsonl").exists()
        ):
            summary = report(output, tasks, guard)
            raise ExecutionError(
                f"Trial has previous paid or ambiguous work: {task['trial_id']}; {summary}"
            )
        print(f"START {i}/9 {design} {task['arm']} seed={task['seed_requested']}", flush=True)
        execute_trials(repo, output, schedule, resources, selected_trial=task["trial_id"])
        row = read(trial_path)
        summary = report(output, tasks, guard)
        print(
            json.dumps(
                {
                    "trial_id": task["trial_id"],
                    "status": row.get("status"),
                    "eligible": row.get("confirmatory_eligible"),
                    "tokens": row.get("total_tokens"),
                    "cost_usd": row.get("measured_cost_usd"),
                    "progress": summary,
                },
                sort_keys=True,
            ),
            flush=True,
        )
        if not audited(row):
            raise ExecutionError(
                f"Trial {task['trial_id']} lacks audited data; stopping further paid calls"
            )
        if require_physical_canary and not row.get("physical_scoring_runs"):
            raise ExecutionError(
                f"Canary {task['trial_id']} has no paired PPA scoring; inspect preserved receipts"
            )
        if require_learner_canary and not _learner_called(row):
            raise ExecutionError(
                f"Canary {task['trial_id']} lacks metered GLM Learner evidence"
            )
    return report(output, tasks, guard)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resources", type=Path, required=True)
    parser.add_argument(
        "--design",
        required=True,
        choices=("counter_12", "rtlopt_mac", "rtlopt_alu64", "rtlopt_fsm"),
    )
    parser.add_argument("--max-trials", type=int, choices=(1, 9), default=9)
    parser.add_argument(
        "--canary-arm",
        choices=("single_shot", "local_feedback", "physical_feedback"),
    )
    parser.add_argument("--require-learner-canary", action="store_true")
    parser.add_argument(
        "--require-physical-canary",
        action="store_true",
        help="Fail the one-trial canary unless a real PPA scoring run was recorded",
    )
    args = parser.parse_args()
    summary = run(
        args.repo.resolve(),
        args.plan.resolve(),
        args.output_dir.resolve(),
        args.resources.resolve(),
        args.design,
        max_trials=args.max_trials,
        canary_arm=args.canary_arm,
        require_physical_canary=args.require_physical_canary,
        require_learner_canary=args.require_learner_canary,
    )
    print(json.dumps(summary, sort_keys=True))
    return int(summary["audited_completed"] < args.max_trials)


if __name__ == "__main__":
    raise SystemExit(main())
