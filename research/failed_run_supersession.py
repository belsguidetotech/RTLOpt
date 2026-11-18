"""Verify a failed original Study D live bundle without erasing its other-design rows.

Each original per-design artifact freezes all 36 trial IDs. Nine trials for the
selected design were attempted; the remaining 27 are blocked schedule projections.
Those other-design projections are not evidence of eligible prior execution.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from research.benchmark_harness import build_schedule


def verify_supersession(bundle: Path, design: str, schedule: dict) -> dict:
    previous = json.loads((bundle / "results/manifests/pilot_schedule.json").read_text())
    if previous.get("input_fingerprint_sha256") != schedule["input_fingerprint_sha256"]:
        raise ValueError("Prior bundle has different frozen trial identities")

    task_map = {task["trial_id"]: task for task in schedule["tasks"]}
    if len(task_map) != 36:
        raise ValueError("Expected 36 unique frozen trial identities")
    own = {trial_id for trial_id, task in task_map.items() if task["design_id"] == design}
    if len(own) != 9:
        raise ValueError("Expected exactly nine trials for selected design")

    files = sorted((bundle / "results/trials").glob("*.json"))
    if len(files) != 36 or {path.stem for path in files} != set(task_map):
        raise ValueError("Prior bundle must preserve all 36 trial projections")

    attempted = 0
    for path in files:
        row = json.loads(path.read_text())
        task = task_map[path.stem]
        if row.get("trial_id") != path.stem or row.get("design_id") != task["design_id"]:
            raise ValueError("Prior trial row does not match frozen identity")
        if row.get("confirmatory_eligible") is True:
            raise ValueError("Supersession refused: prior run includes eligible data")
        if task["design_id"] == design:
            if row.get("status") != "BLOCKED_NOT_EXECUTED":
                attempted += 1
        elif row.get("status") != "BLOCKED_NOT_EXECUTED" or row.get("model_calls") != 0:
            raise ValueError("Another design was executed in the selected old bundle")
    if attempted == 0:
        raise ValueError("Prior bundle contains no attempted design trials")
    return {
        "design_id": design,
        "checked_trial_rows": 36,
        "selected_design_trials": len(own),
        "attempted_design_trials": attempted,
        "confirmatory_eligible": 0,
        "status": "VERIFIED_FAILED_RUN_SUPERSESSION",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument(
        "--design",
        choices=("counter_12", "rtlopt_mac", "rtlopt_alu64", "rtlopt_fsm"),
        required=True,
    )
    parser.add_argument("--plan", type=Path, required=True)
    args = parser.parse_args()
    schedule = build_schedule(Path("."), args.plan)
    print(json.dumps(verify_supersession(args.bundle, args.design, schedule), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
