"""Attach one completed, immutable physical Evaluator replay to Coordinator/Learner.

This command DOES NOT launch GitHub Actions, rerun EDA, or generate RTL.
It validates the local evaluation and evidence, writes a Learner record if absent,
then appends a single Coordinator ledger event. Repeated calls are idempotent.
"""

import argparse
import json
from pathlib import Path

from agents.context import load_design_context
from agents.coordinator import RTLOptCoordinator
from agents.schemas import EvaluationResult


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluation", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--baseline-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("experiments/counter_12"))
    parser.add_argument("--testbench-top", default="counter_12_tb")
    parser.add_argument("--success-marker", default="Your Design Passed")
    parser.add_argument("--liberty", type=Path)
    args = parser.parse_args()

    evaluation = EvaluationResult.model_validate_json(args.evaluation.read_text(encoding="utf-8"))
    coordinator = RTLOptCoordinator(
        campaign_id=evaluation.campaign_id,
        context=load_design_context(args.manifest, args.baseline_report),
        policy=evaluation.request.policy,
        output_dir=args.output_dir,
        testbench_top=args.testbench_top,
        success_marker=args.success_marker,
        liberty=str(args.liberty.resolve()) if args.liberty else None,
        max_iterations=100,
    )
    result = coordinator.attach_completed_evaluation(args.evaluation)
    print(
        json.dumps(
            {
                "evaluation_id": result.evaluation.evaluation_id,
                "evaluation_status": result.evaluation.overall_status,
                "physical_selection": result.disposition,
                "learner_next_action": result.learning.next_action,
                "learning_path": str(
                    args.output_dir.resolve()
                    / result.evaluation.candidate_id
                    / "learning"
                    / result.evaluation.evaluation_id
                    / "learning.json"
                ),
                "feedback_for_designer": result.learning.feedback_for_designer,
                "pareto_candidate_ids": list(result.pareto_candidate_ids),
                "best_physical_candidate_id": coordinator.best_candidate_id,
                "already_attached": result.already_attached,
                "ledger_path": str(args.output_dir.resolve() / f"{evaluation.campaign_id}.jsonl"),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
