"""Aggregate attempt evidence by independent planned trials, not candidates.

Read research.collect records named <20hex-plan-trial-id>-aNN. Missing trials
are NOT_EXECUTED (not optimization failures). A study with absent provenance
or only candidate-level records is not yet eligible for confirmatory claims.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

ATTEMPT = re.compile(r"^(?P<trial>[0-9a-f]{20})-a(?P<number>0*[1-9][0-9]*)$")
ARMS = {"single_shot", "local_feedback", "physical_feedback"}


class TrialAnalysisError(ValueError):
    """Trial outputs cannot be matched fairly to their preregistered plan."""


def _hash(obj: Any) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def analyze(schedule: dict[str, Any], records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if schedule.get("kind") != "RTLOPT_RESEARCH_SCHEDULE":
        raise TrialAnalysisError("Not a frozen RTLOpt research schedule")
    if _hash(schedule["immutable_inputs"]) != schedule.get("input_fingerprint_sha256"):
        raise TrialAnalysisError("Experiment inputs differ from frozen plan hash")
    tasks = {t["trial_id"]: t for t in schedule["tasks"]}
    if len(tasks) != len(schedule["tasks"]):
        raise TrialAnalysisError("Duplicated planned trial identity")
    observed: dict[str, dict[int, dict[str, Any]]] = defaultdict(dict)
    used_run_ids: set[str] = set()
    for r in records:
        m = ATTEMPT.fullmatch(str(r.get("trial_id", "")))
        if not m or m["trial"] not in tasks:
            raise TrialAnalysisError("Attempt is not linked to a planned trial ID")
        trial, n = m["trial"], int(m["number"])
        t = tasks[trial]
        if n > t["max_attempts"] or n in observed[trial]:
            raise TrialAnalysisError("Duplicate or over-budget candidate attempt")
        if (
            r.get("design_id"),
            r.get("split"),
            r.get("method"),
            r.get("model_reported_by_proposal"),
        ) != (t["design_id"], t["split"], t["arm"], t["model"]):
            raise TrialAnalysisError("Recorded attempt differs from planned design/arm/model")
        run = r.get("physical_run_id")
        if run is not None:
            if not str(run).isdecimal() or str(run) in used_run_ids:
                raise TrialAnalysisError("Replayed/duplicate/invalid physical run ID")
            used_run_ids.add(str(run))
            if r.get("physical_status") != "PASS":
                raise TrialAnalysisError("Physical run ID without passing post-route evidence")
        if r.get("physical_selection") == "IMPROVEMENT" and (
            r.get("formal_status") != "PROVED" or r.get("physical_status") != "PASS" or run is None
        ):
            raise TrialAnalysisError("Improvement lacks proved formal and physical evidence")
        observed[trial][n] = r
    results = []
    for trial, t in tasks.items():
        attempts = observed.get(trial, {})
        n_ppa = sum(r.get("physical_status") == "PASS" for r in attempts.values())
        if n_ppa > t["max_physical_runs_for_scoring"]:
            raise TrialAnalysisError("Physical evaluation budget exceeded")
        counts = [r.get("inference_summary", {}).get("call_count") for r in attempts.values()]
        tokens = [
            (r.get("inference_summary", {}).get("prompt_tokens") or 0)
            + (r.get("inference_summary", {}).get("completion_tokens") or 0)
            for r in attempts.values()
        ]
        valid_count = len(counts) == len(attempts) and all(
            type(c) is int and c >= 0 for c in counts
        )
        budget_audited = valid_count and all(
            r.get("inference_provenance") == "HASHED_CALL_EVENTS"
            and all(
                type(r.get("inference_summary", {}).get(k)) is int
                and r["inference_summary"][k] >= 0
                for k in ("prompt_tokens", "completion_tokens")
            )
            for r in attempts.values()
        )
        if budget_audited and (
            sum(counts) > t["max_model_calls"] or sum(tokens) > t["max_total_tokens"]
        ):
            raise TrialAnalysisError("Model call/token budget exceeded")
        results.append(
            {
                "trial_id": trial,
                "design_id": t["design_id"],
                "arm": t["arm"],
                "model": t["model"],
                "split": t["split"],
                "seed_requested": t["seed_requested"],
                "attempts_recorded": len(attempts),
                "physical_scoring_runs": n_ppa,
                "formal_proved_attempts": sum(
                    r.get("formal_status") == "PROVED" for r in attempts.values()
                ),
                "any_verified_ppa_improvement": (
                    any(r.get("physical_selection") == "IMPROVEMENT" for r in attempts.values())
                    if attempts
                    else None
                ),
                "model_usage_audited": bool(budget_audited),
                "model_calls": sum(counts) if budget_audited else None,
                "total_tokens": sum(tokens) if budget_audited else None,
                "status": "NOT_EXECUTED" if not attempts else "ATTEMPTS_RECORDED_NOT_FULLY_AUDITED",
                "reason": (
                    "No attempt records"
                    if not attempts
                    else "Execution/blinding, terminal status and EDA wall-time budgets require "
                    "separate ledger audit before confirmatory hypothesis testing"
                ),
            }
        )
    return sorted(results, key=lambda r: (r["design_id"], r["arm"], r["seed_requested"]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", required=True, type=Path)
    parser.add_argument("--records-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    schedule = json.loads(args.schedule.read_text(encoding="utf-8"))
    records = [
        json.loads(p.read_text(encoding="utf-8")) for p in sorted(args.records_dir.glob("*.json"))
    ]
    result = analyze(schedule, records)
    out = args.output_dir
    if out.exists():
        raise FileExistsError("Trial analysis outputs are append-only; choose new directory")
    out.mkdir(parents=True, exist_ok=False)
    with (out / "trials.json").open("x", encoding="utf-8") as f:
        json.dump(result, f, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")
    with (out / "table-trial-status.csv").open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(result[0]))
        writer.writeheader()
        writer.writerows(result)
    print(
        json.dumps(
            {
                "planned_trials": len(result),
                "attempts_ingested": sum(r["attempts_recorded"] for r in result),
                "status": "NOT_CONFIRMATORY_YET",
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
