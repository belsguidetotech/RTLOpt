"""Fail-closed DAC Table V from the frozen four-design schedule and audited trials.

This is a read-only evidence adapter. Missing trials are NOT optimization failures;
a completed projection is not accepted without its hash-bound trial ledger.
Write into a NEW directory, never the frozen PR #17 checkpoint.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from research.dac_report import (
    read_object,
    sha256,
    table,
    trial_summary,
    validate_completed_trial,
)

FIELDS = [
    "design_id",
    "arm",
    "model",
    "split",
    "requested_seeds",
    "planned_trials",
    "audited_completed_trials",
    "missing_trial_records",
    "blocked_not_executed",
    "other_incomplete_trials",
    "successes",
    "success_at_k",
    "success_at_k_95pct_wilson",
    "formal_and_local_accepted_candidates",
    "verified_pareto_improvements",
    "physical_tradeoff_candidates",
    "area_median_relative_change_pct",
    "fmax_median_relative_change_pct",
    "power_median_relative_change_pct",
    "model_calls",
    "total_tokens",
    "physical_scoring_runs",
    "measured_cost_usd",
    "offline_readiness",
    "readiness_blockers",
    "evidence_status",
]

COMPACT_FIELDS = [
    "design_id",
    "arm",
    "planned_trials",
    "audited_completed_trials",
    "success_at_k",
    "area_median_relative_change_pct",
    "fmax_median_relative_change_pct",
    "power_median_relative_change_pct",
    "evidence_status",
]


def validate_schedule(schedule: dict[str, Any]) -> None:
    if schedule.get("kind") != "RTLOPT_RESEARCH_SCHEDULE":
        raise ValueError("Expected frozen RTLOpt schedule")
    raw = json.dumps(
        schedule["immutable_inputs"],
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    if hashlib.sha256(raw).hexdigest() != schedule.get("input_fingerprint_sha256"):
        raise ValueError("Frozen generalization schedule fingerprint changed")
    tasks = schedule.get("tasks", [])
    identities = [task["trial_id"] for task in tasks]
    if len(identities) != len(set(identities)):
        raise ValueError("Duplicate task identity in schedule")


def build_table_v(
    *,
    schedule: dict[str, Any],
    readiness: dict[str, Any],
    records: list[dict[str, Any]],
    results_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """One row per design/arm/model; only audited terminal trials enter rates."""
    validate_schedule(schedule)
    tasks = {task["trial_id"]: task for task in schedule["tasks"]}
    ready = {item["design_id"]: item for item in readiness.get("designs", [])}
    if len(ready) != len(readiness.get("designs", [])):
        raise ValueError("Duplicate readiness design")
    seen = set()
    for record in records:
        trial_id = record.get("trial_id")
        if trial_id in seen:
            raise ValueError("Duplicate independent trial record")
        seen.add(trial_id)
        task = tasks.get(trial_id)
        if task is None:
            raise ValueError("Trial is not in the frozen generalization schedule")
        if any(
            record.get(key) != task.get(key)
            for key in ("design_id", "arm", "model", "seed_requested")
        ):
            raise ValueError("Trial identity differs from frozen task")
        if record.get("status") == "COMPLETED":
            if results_dir is None:
                raise ValueError("Completed trial requires authoritative ledger directory")
            validate_completed_trial(
                results_dir,
                record,
                task,
                schedule["input_fingerprint_sha256"],
            )
    summaries = {
        (row["design_id"], row["arm"], row["model"]): row for row in trial_summary(records)
    }
    grouped: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for task in schedule["tasks"]:
        grouped[(task["design_id"], task["arm"], task["model"])].append(task)
    records_by_id = {record["trial_id"]: record for record in records}
    output: list[dict[str, Any]] = []
    for (design, arm, model), group in sorted(grouped.items()):
        observed = [
            records_by_id[task["trial_id"]] for task in group if task["trial_id"] in records_by_id
        ]
        summary = summaries.get((design, arm, model), {})
        state = ready.get(design)
        if state is None:
            raise ValueError(f"Missing readiness audit: {design}")
        count = summary.get("audited_completed_trials", 0)
        split = {task["split"] for task in group}
        if len(split) != 1:
            raise ValueError("Mixed data splits in one design/arm group")
        output.append(
            {
                "design_id": design,
                "arm": arm,
                "model": model,
                "split": next(iter(split)),
                "requested_seeds": ",".join(str(t["seed_requested"]) for t in group),
                "planned_trials": len(group),
                "audited_completed_trials": count,
                "missing_trial_records": len(group) - len(observed),
                "blocked_not_executed": sum(
                    r.get("status") == "BLOCKED_NOT_EXECUTED" for r in observed
                ),
                "other_incomplete_trials": len(observed)
                - count
                - sum(r.get("status") == "BLOCKED_NOT_EXECUTED" for r in observed),
                "successes": summary.get("successes"),
                "success_at_k": summary.get("success_at_k"),
                "success_at_k_95pct_wilson": summary.get("success_at_k_95pct_wilson"),
                "formal_and_local_accepted_candidates": summary.get("accepted_candidates"),
                "verified_pareto_improvements": summary.get("pareto_improvement_candidates"),
                "physical_tradeoff_candidates": summary.get("physical_tradeoff_candidates"),
                "area_median_relative_change_pct": summary.get("area_median_relative_change_pct"),
                "fmax_median_relative_change_pct": summary.get("fmax_median_relative_change_pct"),
                "power_median_relative_change_pct": summary.get("power_median_relative_change_pct"),
                "model_calls": summary.get("model_calls"),
                "total_tokens": summary.get("total_tokens"),
                "physical_scoring_runs": summary.get("physical_scoring_runs"),
                "measured_cost_usd": summary.get("measured_cost_usd"),
                "offline_readiness": state.get("status", "UNKNOWN"),
                "readiness_blockers": ";".join(state.get("blockers", [])),
                "evidence_status": "PARTIAL_AUDITED_COHORT"
                if count and count < len(group)
                else "AUDITED_COHORT"
                if count == len(group)
                else "NO_AUDITED_OBSERVATIONS",
            }
        )
    return output


def export(
    *,
    schedule_path: Path,
    readiness_path: Path,
    output_dir: Path,
    trial_results: Path | None = None,
) -> list[dict[str, Any]]:
    """Generate provenance-annotated Table V without modifying source evidence."""
    schedule = read_object(schedule_path)
    readiness = read_object(readiness_path)
    trial_paths = sorted((trial_results / "trials").glob("*.json")) if trial_results else []
    records = [read_object(path) for path in trial_paths]
    rows = build_table_v(
        schedule=schedule,
        readiness=readiness,
        records=records,
        results_dir=trial_results,
    )
    output_dir.mkdir(parents=True, exist_ok=False)
    table(output_dir, "table5_cross_design_generalization", rows, FIELDS)
    table(output_dir, "table5_cross_design_compact", rows, COMPACT_FIELDS)
    provenance = {
        "schema_version": "1.0",
        "kind": "GENERALIZATION_TABLE_SOURCE_BINDINGS",
        "scope": "Independent preregistered trials; missing is not failure",
        "sources": [
            {"path": str(path), "sha256": sha256(path)}
            for path in (schedule_path, readiness_path, *trial_paths)
        ],
        "audited_completed_trials": sum(r["audited_completed_trials"] for r in rows),
        "planned_trials": sum(r["planned_trials"] for r in rows),
        "results_dir": str(trial_results) if trial_results else None,
    }
    (output_dir / "table5_inputs.json").write_text(
        json.dumps(provenance, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--schedule",
        type=Path,
        default=Path("research/results/dac/manifests/generalization_schedule.json"),
    )
    parser.add_argument(
        "--readiness",
        type=Path,
        default=Path("research/results/dac/manifests/generalization_readiness.json"),
    )
    parser.add_argument("--trial-results", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    rows = export(
        schedule_path=args.schedule,
        readiness_path=args.readiness,
        trial_results=args.trial_results,
        output_dir=args.output_dir,
    )
    print(
        json.dumps(
            {
                "status": "EXPORTED_NOT_EXECUTED",
                "table": str(args.output_dir / "table5_cross_design_generalization.csv"),
                "planned": sum(row["planned_trials"] for row in rows),
                "audited_completed": sum(row["audited_completed_trials"] for row in rows),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
