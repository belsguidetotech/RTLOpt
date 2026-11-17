"""No-spend Experiment D rehearsal: real local gates and four-job reconciliation.

Never imports the live operations adapter or dispatches model/physical requests.
Golden local measurements and deterministic mutations are controls, not D trials.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from research.benchmark_harness import build_schedule
from research.dac_baseline_validation import validate_baseline
from research.trial_executor import (
    blocked_trial,
    budget_manifest,
    digest,
    freeze,
    readiness,
    write_new,
)

PLAN = "configs/experiments/dac_sonnet_glm_generalization_v2.toml"


def run(repo: Path, output: Path, *, reference_root: Path | None = None) -> dict:
    repo, output = repo.resolve(), output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    plan = repo / PLAN
    schedule = build_schedule(repo, plan)
    baseline_audits = []
    resources = {"benchmarks": {}}
    if reference_root is not None:
        for design in schedule["immutable_inputs"]["benchmarks"]:
            path = reference_root / design["id"] / "baseline_report.json"
            baseline_audits.append(
                {"design_id": design["id"], **validate_baseline(repo, design, path, digest(path))}
            )
            resources["benchmarks"][design["id"]] = {
                "baseline_report": str(path.resolve()),
                "baseline_sha256": digest(path),
            }
    ready = readiness(repo, schedule, resources)
    bundles = {}
    for design in schedule["immutable_inputs"]["benchmarks"]:
        identity = design["id"]
        root = output / identity / "results"
        frozen = freeze(repo, plan, root, resume=False)
        assert freeze(repo, plan, root, resume=True) == frozen
        write_new(root / "manifests/readiness.json", ready)
        write_new(root / "manifests/budget.json", budget_manifest(schedule))
        for task in schedule["tasks"]:
            if task["design_id"] != identity:
                continue
            write_new(
                root / "trials" / f"{task['trial_id']}.json",
                blocked_trial(task, ["NO_SPEND_REHEARSAL_NOT_DISPATCHED"]),
            )
        bundles[identity] = root
    from research.generalization_evidence import reconcile

    reconcile(
        schedule_path=bundles["counter_12"] / "manifests/pilot_schedule.json",
        bundles=bundles,
        output_dir=output / "reconciled",
    )
    summary = {
        "kind": "EXPERIMENT_D_NO_SPEND_REHEARSAL",
        "protocol_sha256": digest(plan),
        "input_fingerprint_sha256": schedule["input_fingerprint_sha256"],
        "planned_independent_trial_slots": 36,
        "executed_independent_trials": 0,
        "model_calls": 0,
        "remote_physical_dispatches": 0,
        "measured_inference_cost_usd": None,
        "physical_measurements": None,
        "freeze_resume_and_four_bundle_reconciliation": "PASS",
        "tools": {
            name: shutil.which(name)
            for name in ("iverilog", "vvp", "yosys", "eqy", "gh", "openroad")
        },
        "reference_baseline_audits": baseline_audits,
        "readiness": ready,
        "budget": budget_manifest(schedule),
    }
    write_new(output / "rehearsal.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--reference-root", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            run(args.repo, args.output_dir, reference_root=args.reference_root), sort_keys=True
        )
    )


if __name__ == "__main__":
    main()
