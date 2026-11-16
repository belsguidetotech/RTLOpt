"""Explicit opt-in entry point for a bounded Academy three-agent campaign.

Run from the repository root on an authorized machine with Academy, Qwen,
the selected EDA executables, and a verified baseline report available.
"""

import argparse
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from agents.context import load_design_context
from agents.coordinator import RTLOptCoordinator
from agents.schemas import EvaluationPolicy
from agents.toolchain_preflight import run_preflight, save_snapshot


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--baseline-report", required=True, type=Path)
    parser.add_argument("--output-dir", default=Path("experiments/counter_12"), type=Path)
    parser.add_argument("--testbench-top", required=True)
    parser.add_argument("--success-marker", required=True)
    parser.add_argument("--liberty", type=Path)
    parser.add_argument("--campaign-id", default=f"campaign-{uuid4().hex[:12]}")
    parser.add_argument("--max-iterations", type=int, default=1)
    parser.add_argument(
        "--feedback-mode",
        choices=("auto", "none", "local", "physical"),
        default="auto",
        help="Evidence visible to next Designer; physical scoring stays independent",
    )
    parser.add_argument(
        "--feedback-from-learning",
        type=Path,
        help="Hash-verify a prior physical replay learning record via Coordinator ledger",
    )
    parser.add_argument("--technology-mapping", action="store_true")
    parser.add_argument(
        "--physical-auto",
        action="store_true",
        help="After each local evaluation, publish candidate, run GitHub OpenROAD, replay and attach",
    )
    parser.add_argument("--physical-allow-git-push", action="store_true")
    parser.add_argument(
        "--physical-github-repo", help="Required owner/repository, e.g. belsguidetotech/RTLOpt"
    )
    parser.add_argument(
        "--physical-branch", help="Existing remote test/, automation/, or physical/ branch"
    )
    parser.add_argument(
        "--physical-pins", type=Path, default=Path("configs/toolchains/openroad_orfs.toml")
    )
    parser.add_argument(
        "--physical-workflow",
        default="counter12-candidate-ppa.yml",
        choices=("counter12-candidate-ppa.yml", "rtlrecipe-candidate-ppa.yml"),
    )
    parser.add_argument("--physical-artifact-dir", type=Path, default=Path("reports/physical_runs"))
    parser.add_argument("--physical-poll-seconds", type=float, default=20)
    parser.add_argument("--physical-timeout-seconds", type=float, default=7200)
    parser.add_argument(
        "--toolchain-config",
        type=Path,
        help="Verify a pinned OSS CAD Suite and add its executables to this process's PATH",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Explicitly authorize Qwen generation and local EDA execution",
    )
    return parser.parse_args()


async def main() -> None:
    args = parse_args()
    if args.physical_auto:
        if not args.execute:
            raise ValueError("--physical-auto requires --execute (model inference and EDA)")
        if not args.physical_allow_git_push:
            raise ValueError("--physical-auto requires --physical-allow-git-push")
        if not args.physical_github_repo or not args.physical_branch:
            raise ValueError(
                "--physical-auto requires --physical-github-repo and --physical-branch"
            )
        if args.max_iterations > 100:
            raise ValueError("Physical automation iteration budget exceeds 100")
    mode = (
        ("physical" if args.physical_auto else "local")
        if args.feedback_mode == "auto"
        else args.feedback_mode
    )
    if mode == "physical" and not args.physical_auto:
        raise ValueError("Physical-feedback arm needs --physical-auto")
    if mode in {"none", "local"} and args.feedback_from_learning is not None:
        raise ValueError("Blinded experimental arms cannot use --feedback-from-learning")
    context = load_design_context(args.manifest, args.baseline_report)
    stages = list(EvaluationPolicy().enabled_stages)
    if args.technology_mapping:
        if args.liberty is None or not args.liberty.is_file():
            raise ValueError("Technology mapping requires an existing --liberty file")
        stages.append("technology_mapping")
    policy = EvaluationPolicy(enabled_stages=tuple(stages))
    initial_feedback = None
    if args.feedback_from_learning is not None:
        from agents.physical_feedback import load_attached_feedback

        initial_feedback = load_attached_feedback(
            args.feedback_from_learning, context=context, output_dir=args.output_dir
        )
    from agents.run_designer import load_configured_inference_policy

    configured_provider = os.environ.get("RTLOPT_DESIGNER_PROVIDER")
    if configured_provider is None:
        import yaml

        from agents.run_designer import CONFIG_PATH

        configured_provider = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))["designer"]["provider"]
    inference_policy = load_configured_inference_policy(configured_provider)
    coordinator = RTLOptCoordinator(
        campaign_id=args.campaign_id,
        context=context,
        policy=policy,
        output_dir=args.output_dir,
        testbench_top=args.testbench_top,
        success_marker=args.success_marker,
        liberty=str(args.liberty.resolve()) if args.liberty else None,
        max_iterations=args.max_iterations,
        continue_after_inference_failure=inference_policy.continue_after_failure,
        inference_policy_sha256=inference_policy.sha256,
    )
    print(f"Design: {context.design_id}, top: {context.top_module}")
    print(f"Campaign: {args.campaign_id}, maximum attempts: {args.max_iterations}")
    print(f"Evaluation stages: {', '.join(policy.enabled_stages)}")
    print(f"Feedback visibility: {mode}")
    if initial_feedback is not None:
        print("Next Designer iteration will receive prior hash-verified Learner feedback.")
    if args.physical_auto:
        print(
            "Physical loop enabled: local formal gates -> pinned GitHub PPA -> replay -> Coordinator/Learner feedback."
        )
    if args.toolchain_config is not None:
        snapshot = run_preflight(args.toolchain_config)
        print(f"Toolchain: {snapshot['toolchain']}, release {snapshot['release']}")
        for name, info in snapshot["tools"].items():
            print(f"  {name}: {info['version']} ({info['path']})")
        if args.execute:
            record = save_snapshot(snapshot, args.output_dir / f"{args.campaign_id}.toolchain.json")
            print(f"Toolchain evidence: {record}")
    if not args.execute:
        print("Validated configuration only; no model inference or EDA executed.")
        print("Pass --execute to launch Academy Designer, Evaluator and Learner agents.")
        return

    # Imports are delayed so the non-executing validation path needs no GPU stack.
    from academy.exchange import LocalExchangeFactory
    from academy.manager import Manager

    from agents.designer import DesignerAgent
    from agents.evaluator import EvaluatorAgent
    from agents.learner import LearnerAgent
    from agents.run_designer import load_designer_kwargs

    async def after_local_evaluation(outcome):
        # This callback runs before the next Designer generation; no stale
        # pre-route Learner lesson can take precedence over real physical PPA.
        from agents.physical_automation import PhysicalAutomation, PhysicalAutomationConfig

        config = PhysicalAutomationConfig(
            repo_root=Path.cwd(),
            proposal=Path(args.output_dir) / outcome.proposal.candidate_id / "proposal.json",
            manifest=args.manifest,
            baseline_report=args.baseline_report,
            pins=args.physical_pins,
            output_dir=args.output_dir,
            artifact_dir=args.physical_artifact_dir,
            github_repo=args.physical_github_repo,
            branch=args.physical_branch,
            campaign_id=f"{args.campaign_id}-physical",
            testbench_top=args.testbench_top,
            success_marker=args.success_marker,
            liberty=args.liberty,
            poll_seconds=args.physical_poll_seconds,
            timeout_seconds=args.physical_timeout_seconds,
            allow_push=True,
            workflow=args.physical_workflow,
        )
        # Synchronous git/gh/EDA operations run off the Academy event loop.
        result = await asyncio.to_thread(PhysicalAutomation(config).run)
        print(
            f"{outcome.proposal.candidate_id}: routed {result['physical_selection']}, "
            f"GitHub run {result['run_id']}, evaluation {result['evaluation_id']}"
        )
        return result["feedback_for_designer"]

    with ThreadPoolExecutor() as executor:
        async with await Manager.from_exchange_factory(
            factory=LocalExchangeFactory(), executors=executor
        ) as manager:
            designer = await manager.launch(DesignerAgent(**load_designer_kwargs()))
            evaluator = await manager.launch(EvaluatorAgent())
            learner = await manager.launch(LearnerAgent())
            outcomes = await coordinator.run_campaign(
                designer=designer,
                evaluator=evaluator,
                learner=learner,
                initial_feedback=initial_feedback,
                post_evaluation=after_local_evaluation if args.physical_auto else None,
                feedback_mode=mode,
            )
            for outcome in outcomes:
                candidate_id = outcome.proposal.candidate_id if outcome.proposal else "NO_CANDIDATE"
                print(
                    f"{candidate_id}: {outcome.disposition}, "
                    "evaluation="
                    f"{outcome.evaluation.overall_status if outcome.evaluation else 'NOT_RUN'}, "
                    f"learning={outcome.learning.next_action if outcome.learning else 'NOT_RUN'}, "
                    f"reason={outcome.reason or 'NONE'}"
                )
            if outcomes and all(item.disposition == "INFERENCE_FAILED" for item in outcomes):
                raise SystemExit("Campaign exhausted: all attempts failed during inference")


if __name__ == "__main__":
    asyncio.run(main())
