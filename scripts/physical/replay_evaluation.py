"""Re-evaluate a persisted Designer proposal using downloaded paired ORFS PPA.

Requires the OSS CAD Suite on PATH. The default policy independently re-runs
Icarus simulation and EQY formal proof; a remote PPA PASS alone is insufficient.
Creates a NEW, immutable evaluation ID, never edits a prior evaluation.
"""

import argparse
import json
from pathlib import Path

from agents.candidate_handoff import build_evaluation_request
from agents.context import load_design_context
from agents.evaluation_engine import EvaluationEngine
from agents.schemas import EvaluationPolicy


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proposal", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--baseline-report", type=Path, required=True)
    parser.add_argument("--physical-comparison", type=Path, required=True)
    parser.add_argument("--physical-artifact-root", type=Path, required=True)
    parser.add_argument("--physical-pins", type=Path, required=True)
    parser.add_argument("--testbench-top", default="counter_12_tb")
    parser.add_argument("--success-marker", default="Your Design Passed")
    parser.add_argument("--evaluation-id", required=True)
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--liberty", type=Path)
    args = parser.parse_args()

    context = load_design_context(args.manifest, args.baseline_report)
    enabled = list(EvaluationPolicy().enabled_stages)
    if args.liberty is not None:
        enabled.append("technology_mapping")
    enabled.append("physical_ppa")
    required = ("compilation", "functional_simulation", "formal_equivalence", "physical_ppa")
    policy = EvaluationPolicy(
        enabled_stages=tuple(enabled),
        required_gates=required,
        require_physical_ppa_for_eligibility=True,
        total_timeout_seconds=1800,
    )
    request, attempt_root = build_evaluation_request(
        args.proposal,
        context=context,
        policy=policy,
        campaign_id=args.campaign_id,
        evaluation_id=args.evaluation_id,
    )
    result, output = EvaluationEngine().evaluate(
        request,
        candidate_root=attempt_root,
        testbench_top=args.testbench_top,
        success_marker=args.success_marker,
        liberty=args.liberty,
        physical_comparison=args.physical_comparison,
        physical_artifact_root=args.physical_artifact_root,
        physical_pins=args.physical_pins,
    )
    print(
        json.dumps(
            {
                "evaluation_id": result.evaluation_id,
                "overall_status": result.overall_status,
                "physical_status": result.stages.get("physical_ppa").status
                if "physical_ppa" in result.stages
                else "NOT_RUN",
                "evaluation_path": str(output) if output is not None else None,
            },
            indent=2,
        )
    )
    return 0 if result.overall_status == "ELIGIBLE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
