"""Create deterministic research tables from immutable RTLOpt trial records.

This legacy utility summarizes candidate attempts, not independent trials.
Use research.dac_report for trial-level Success@K. Never count the same physical
run twice or substitute missing PPA values with zero.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

from research.collect import load_object

METRICS = (
    "final_stdcell_area_um2",
    "setup_wns_ns",
    "hold_wns_ns",
    "estimated_fmax_mhz",
    "estimated_power_mw",
)


def summarize(paths: list[Path]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    seen_trials: set[tuple[str, str, str]] = set()
    seen_runs: set[str] = set()
    records: list[dict[str, Any]] = []
    for path in sorted(paths):
        row = load_object(path)
        if row.get("schema_version") != "1.0":
            raise ValueError(f"Unknown research record schema: {path}")
        required = (
            "method",
            "design_id",
            "trial_id",
            "candidate_sha256",
            "split",
            "overall_status",
        )
        if any(not row.get(field) for field in required):
            raise ValueError(f"Incomplete research record: {path}")
        key = (row["method"], row["design_id"], row["trial_id"])
        if key in seen_trials:
            raise ValueError(f"Duplicate method/design/trial: {key}")
        seen_trials.add(key)
        physical_id = row.get("physical_run_id")
        if physical_id is not None:
            run_key = str(physical_id)
            if run_key in seen_runs:
                raise ValueError("A replayed physical run cannot count as a new trial")
            seen_runs.add(run_key)
        records.append(row)
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        grouped[(row["split"], row["method"], row["design_id"])].append(row)
    summary = []
    for (split, method, design), trials in sorted(grouped.items()):
        n = len(trials)
        formal = sum(r.get("formal_status") == "PROVED" for r in trials)
        physical = sum(r.get("physical_status") == "PASS" for r in trials)
        improved = sum(r.get("physical_selection") == "IMPROVEMENT" for r in trials)
        item: dict[str, Any] = {
            "split": split,
            "method": method,
            "design_id": design,
            "attempts": n,
            "formal_proved": formal,
            "physical_passed": physical,
            "nonregressing_improvements": improved,
            "formal_pass_rate": formal / n,
            "physical_pass_rate": physical / n,
            "improvement_rate_over_all_attempts": improved / n,
            "inference_records_with_call_provenance": sum(
                r.get("inference_provenance") == "HASHED_CALL_EVENTS" for r in trials
            ),
            "independent_ppa_runs": physical,  # Legacy name: unique runs, NOT statistical trials.
            "unique_physical_run_ids": physical,
            "statistical_unit": "candidate_attempt_not_independent_trial",
            "independent_trial_count": None,
            "confidence_interval": None if n < 3 else "NOT_COMPUTED",
            "reason": (
                "Candidate-attempt records do not establish independent trial sample size; "
                "use the preregistered executor trial ledger and research.dac_report"
            ),
        }
        # Keep the metric endpoints distinct: no synthesis-only value in routed PPA.
        for metric in METRICS:
            values = [
                r.get("ppa_metrics", {}).get(metric, {}).get("relative_change_pct")
                for r in trials
                if r.get("physical_status") == "PASS"
            ]
            observed = [float(v) for v in values if isinstance(v, (int, float))]
            item[f"{metric}_n"] = len(observed)
            item[f"{metric}_mean_candidate_minus_baseline_pct"] = (
                mean(observed) if observed else None
            )
        summary.append(item)
    return records, summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    paths = sorted(args.records_dir.glob("*.json"))
    if not paths:
        raise ValueError("No research records found")
    records, summary = summarize(paths)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "attempts.csv"
    summary_path = args.output_dir / "summary.json"
    if csv_path.exists() or summary_path.exists():
        raise FileExistsError("Analysis is immutable; use a new output directory")
    flat = []
    for r in records:
        flat.append({k: v for k, v in r.items() if not isinstance(v, dict)})
    with csv_path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=sorted({k for row in flat for k in row}))
        writer.writeheader()
        writer.writerows(flat)
    with summary_path.open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")
    print(json.dumps({"rows": len(records), "groups": len(summary), "csv": str(csv_path)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
