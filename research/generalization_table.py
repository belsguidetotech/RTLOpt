"""Fail-closed DAC Table V from the frozen four-design schedule and audited trials.

This is a read-only evidence adapter. Missing trials are NOT optimization failures;
a completed projection is not accepted without its hash-bound trial ledger.
Write into a NEW directory, never the frozen PR #17 checkpoint.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from itertools import product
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
    "observed_execution_wall_seconds",
    "source_fingerprint_sha256",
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
    inputs = schedule["immutable_inputs"]
    if "benchmarks" in inputs:
        from research.benchmark_harness import _canonical, _hash

        expected = {}
        for design, arm, model, seed in product(
            inputs["benchmarks"], inputs["arms"], inputs["models"], inputs["seeds"]
        ):
            identity = _hash(
                _canonical([schedule["input_fingerprint_sha256"], design["id"], arm, model, seed])
            )[:20]
            expected[identity] = {
                "design_id": design["id"],
                "arm": arm,
                "model": model,
                "seed_requested": seed,
                "split": design["split"],
                "max_attempts": inputs["attempts"],
                "max_physical_runs_for_scoring": inputs["physical_budget_for_scoring_each_arm"],
                "max_model_calls": inputs["model_call_budget"],
                "max_total_tokens": inputs["token_budget"],
                "max_eda_wall_seconds": inputs["eda_wall_seconds_budget"],
            }
        if set(identities) != set(expected) or any(
            task.get(key) != value
            for task in tasks
            for key, value in expected[task["trial_id"]].items()
        ):
            raise ValueError(
                "Trial tasks differ from immutable preregistered design/arm/seed budgets"
            )


def validate_trial_projection(root: Path, record: dict, task: dict, fingerprint: str) -> None:
    """Bind local verdicts and accounting to receipts before aggregating Table V."""
    from agents.candidate_handoff import EVALUATABLE_STATUSES
    from agents.rtl_novelty import cosmetic_fingerprint
    from agents.schemas import CandidateProposal
    from research.trial_executor import TrialStore
    from research.trial_runtime import selected_feedback

    store = TrialStore(root, task, fingerprint)
    store.verify()
    intents = [e["payload"]["key"] for e in store.events if e["event"] == "INTENT"]
    done = [e["payload"]["key"] for e in store.events if e["event"] == "DONE"]
    if (
        len(intents) != len(set(intents))
        or len(done) != len(set(done))
        or set(intents) != set(done)
    ):
        raise ValueError("Completed trial has unresolved or duplicate stage intents/receipts")
    valid_keys = {
        f"{index}:{stage}"
        for index in range(1, len(record["attempts"]) + 1)
        for stage in (
            "generate",
            "evaluate",
            "learn",
            "reflect_local",
            "physical",
            "reflect_physical",
        )
    }
    if any(key not in valid_keys for key in done):
        raise ValueError("Completed ledger contains an unplanned attempt/stage")
    local = physical = None
    fingerprints = set()
    runs = set()
    handoffs = 0
    for index, attempt in enumerate(record["attempts"], 1):
        if attempt.get("attempt") != index:
            raise ValueError("Trial attempt ordering differs from ledger")
        feedback, source = selected_feedback(task["arm"], local, physical)
        feedback_hash = hashlib.sha256(feedback.encode()).hexdigest() if feedback else None
        if (
            attempt.get("feedback_sha256") != feedback_hash
            or attempt.get("feedback_source") != source
        ):
            raise ValueError("Trial feedback lineage differs from validated prior receipts")
        handoffs += bool(index > 1 and source)
        generated = store.receipt(f"{index}:generate")
        evaluated = store.receipt(f"{index}:evaluate")
        physical_receipt = store.receipt(f"{index}:physical")
        proposal = None
        if generated is not None and generated.get("status") != "INFERENCE_FAILED":
            proposal = CandidateProposal.model_validate(generated)
            proposal_path = Path(proposal.rtl_path).parent / "proposal.json"
            if (
                attempt.get("proposal_path") != str(proposal_path)
                or CandidateProposal.model_validate_json(proposal_path.read_text()) != proposal
                or sha256(Path(proposal.rtl_path)) != proposal.candidate_sha256
                or proposal.model != task["model"]
                or proposal.learning_feedback_sha256 != feedback_hash
            ):
                raise ValueError("Generated proposal differs from trial model/RTL/feedback receipt")
            candidate_fingerprint = cosmetic_fingerprint(Path(proposal.rtl_path).read_text())
            repeat = candidate_fingerprint in fingerprints
            fingerprints.add(candidate_fingerprint)
            if attempt.get("cosmetic_repeat") is not repeat:
                raise ValueError("Trial cosmetic-repeat classification differs from candidate RTL")
            should_evaluate = proposal.status in EVALUATABLE_STATUSES and not repeat
        else:
            should_evaluate = False
        if (evaluated is not None) != should_evaluate:
            raise ValueError(
                "Local evaluation receipt missing or unexpected for generated candidate"
            )
        if evaluated is not None:
            for key, value in evaluated.items():
                if attempt.get(key) != value:
                    raise ValueError("Local verdict differs from authoritative evaluation receipt")
            local = store.receipt(f"{index}:learn")
            if local is None:
                raise ValueError("Completed evaluation lacks deterministic learner receipt")
            if (
                "learner_model" in task
                and task["arm"] == "local_feedback"
                and index < task["max_attempts"]
            ):
                local = store.receipt(f"{index}:reflect_local")
                if local is None:
                    raise ValueError("Completed local-feedback trial lacks learner-model receipt")
        elif any(attempt.get(key) is not None for key in ("formal_status", "overall_status")):
            raise ValueError("Local verdict has no evaluation receipt")
        projected_run = attempt.get("physical_run_id")
        if (physical_receipt is not None) != (projected_run is not None):
            raise ValueError("Trial projection hides or invents a physical receipt")
        if (
            evaluated is not None
            and evaluated.get("overall_status") == "VERIFIED"
            and evaluated.get("formal_status") == "PROVED"
            and physical_receipt is None
            and len(runs) < task["max_physical_runs_for_scoring"]
        ):
            raise ValueError("Completed verified candidate omitted available physical scoring")
        if physical_receipt is not None:
            if (
                evaluated is None
                or evaluated.get("overall_status") != "VERIFIED"
                or evaluated.get("formal_status") != "PROVED"
            ):
                raise ValueError("Physical receipt lacks verified local correctness gates")
            run = str(physical_receipt["run_id"])
            if (
                str(projected_run) != run
                or run in runs
                or attempt.get("physical_selection") != physical_receipt["physical_selection"]
            ):
                raise ValueError("Trial physical disposition/run differs from its receipt")
            runs.add(run)
            physical = physical_receipt
            if (
                "learner_model" in task
                and task["arm"] == "physical_feedback"
                and index < task["max_attempts"]
            ):
                reflection = store.receipt(f"{index}:reflect_physical")
                if reflection is None:
                    raise ValueError(
                        "Completed physical-feedback trial lacks learner-model receipt"
                    )
                physical = {**physical, **reflection}
        elif attempt.get("physical_selection") is not None or attempt.get("collected_evidence"):
            raise ValueError("Physical claim has no independent run receipt")
    eligible = (
        record.get("evidence_origin") == "NEW_PREREGISTERED_TRIAL"
        and record.get("budget_audited") is True
    )
    expected_success = (
        any(attempt.get("physical_selection") == "IMPROVEMENT" for attempt in record["attempts"])
        if eligible
        else None
    )
    if (
        record.get("feedback_lineage_audited") is not True
        or record.get("confirmatory_eligible") is not eligible
        or record.get("any_verified_ppa_improvement") is not expected_success
    ):
        raise ValueError(
            "Trial eligibility/success projection differs from audited terminal evidence"
        )
    if record.get("physical_scoring_runs") != len(runs):
        raise ValueError("Physical scoring count differs from authoritative receipts")
    if "physical_feedback_handoffs" in record and record["physical_feedback_handoffs"] != (
        handoffs if task["arm"] == "physical_feedback" else 0
    ):
        raise ValueError("Physical feedback handoff count differs from validated lineage")
    for event in store.events:
        if event["event"] in {"STAGE_OBSERVED", "WALL_RESERVED"}:
            value = event["payload"].get(
                "elapsed_seconds" if event["event"] == "STAGE_OBSERVED" else "seconds"
            )
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("Invalid observed/reserved execution time")
    expected = {
        "attempts_consumed": sum(
            e["event"] == "INTENT" and e["payload"]["key"].endswith(":generate")
            for e in store.events
        ),
        "physical_runs_reserved": sum(
            e["event"] == "INTENT" and e["payload"]["key"].endswith(":physical")
            for e in store.events
        ),
        "observed_execution_wall_seconds": sum(
            e["payload"]["elapsed_seconds"] for e in store.events if e["event"] == "STAGE_OBSERVED"
        ),
        "reserved_execution_wall_seconds": sum(
            e["payload"]["seconds"] for e in store.events if e["event"] == "WALL_RESERVED"
        ),
    }
    if any(record.get(key) != value for key, value in expected.items()):
        raise ValueError("Trial execution accounting differs from ledger")
    for observed, limit in (
        ("attempts_consumed", "max_attempts"),
        ("physical_runs_reserved", "max_physical_runs_for_scoring"),
        ("reserved_execution_wall_seconds", "max_eda_wall_seconds"),
        ("model_calls", "max_model_calls"),
        ("allocated_tokens", "max_total_tokens"),
    ):
        if record[observed] > task[limit]:
            raise ValueError("Trial exceeded frozen execution budget")


def build_table_v(
    *,
    schedule: dict[str, Any],
    readiness: dict[str, Any],
    records: list[dict[str, Any]],
    results_dir: Path | None = None,
    results_dirs: dict[str, Path] | None = None,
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
        if record.get("evidence_origin") not in {None, "NEW_PREREGISTERED_TRIAL"}:
            raise ValueError("Historical or synthetic evidence is not an independent D trial")
        if record.get("status") == "COMPLETED":
            root = (results_dirs or {}).get(trial_id, results_dir)
            if root is None:
                raise ValueError("Completed trial requires authoritative ledger directory")
            validate_completed_trial(
                root,
                record,
                task,
                schedule["input_fingerprint_sha256"],
            )
            validate_trial_projection(root, record, task, schedule["input_fingerprint_sha256"])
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
                "observed_execution_wall_seconds": summary.get("observed_execution_wall_seconds"),
                "source_fingerprint_sha256": schedule["input_fingerprint_sha256"],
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
