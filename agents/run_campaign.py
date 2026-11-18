"""Explicit opt-in entry point for a bounded Academy three-agent campaign.

Supports deterministic Learner (default), optional LLM strategy reflection,
and conservative cosmetic-RTL repetition detection. Deterministic Evaluator,
Learner evidence, and physical PPA selection remain authoritative.
"""

import argparse
import asyncio
import hashlib
import json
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
        choices=("auto", "none", "local", "local_seeded", "physical"),
        default="auto",
        help="Evidence visible to next Designer; physical scoring stays independent",
    )
    parser.add_argument(
        "--feedback-from-learning",
        type=Path,
        help="Hash-verify a prior physical replay learning record via Coordinator ledger",
    )
    parser.add_argument(
        "--feedback-from-local-learning",
        type=Path,
        help="Seed a new, explicitly non-blinded local campaign from a completed "
        "hash-verified local Learner record",
    )
    parser.add_argument("--technology-mapping", action="store_true")
    parser.add_argument(
        "--physical-auto",
        action="store_true",
        help="After each verified local evaluation, run pinned GitHub PPA, replay and attach",
    )
    parser.add_argument("--physical-allow-git-push", action="store_true")
    parser.add_argument(
        "--physical-create-branch",
        action="store_true",
        help="Create a dedicated physical/ branch after local correctness verification",
    )
    parser.add_argument(
        "--physical-github-repo", help="Required owner/repository, e.g. belsguidetotech/RTLOpt"
    )
    parser.add_argument(
        "--physical-branch", help="Existing remote test/, automation/, or physical/"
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
        "--learner-mode",
        choices=("deterministic", "reflective"),
        default="deterministic",
        help="Optional evidence-bound LLM strategy critic; never replaces deterministic scoring",
    )
    parser.add_argument("--reject-cosmetic-duplicates", action="store_true")
    parser.add_argument("--learner-model", default=os.environ.get("RTLOPT_LEARNER_MODEL"))
    parser.add_argument("--learner-base-url", default=os.environ.get("RTLOPT_LEARNER_BASE_URL"))
    parser.add_argument(
        "--learner-provider", default=os.environ.get("RTLOPT_LEARNER_OPENROUTER_PROVIDER")
    )
    parser.add_argument(
        "--learner-seed", type=int, default=int(os.getenv("RTLOPT_LEARNER_SEED", "11"))
    )
    parser.add_argument("--learner-max-tokens", type=int, default=2048)
    parser.add_argument("--learner-timeout-seconds", type=float, default=180.0)
    parser.add_argument(
        "--learner-api-key-env",
        default="RTLOPT_LEARNER_API_KEY",
        help="Name of the environment variable holding the learner key; not the key itself",
    )
    parser.add_argument(
        "--fail-on-inference-failure",
        action="store_true",
        help="Fail hosted campaigns that do not finish because a Designer call failed",
    )
    parser.add_argument(
        "--execute", action="store_true", help="Explicit authorization for inference and EDA"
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
        if args.physical_create_branch and not args.physical_branch.startswith("physical/"):
            raise ValueError("Automatic publication needs a dedicated physical/ branch")
        if args.max_iterations > 100:
            raise ValueError("Physical automation iteration budget exceeds 100")
    elif args.physical_create_branch:
        raise ValueError("--physical-create-branch requires approved --physical-auto")
    mode = (
        ("physical" if args.physical_auto else "local")
        if args.feedback_mode == "auto"
        else args.feedback_mode
    )
    if mode == "physical" and not args.physical_auto:
        raise ValueError("Physical-feedback arm needs --physical-auto")
    if mode in {"none", "local", "local_seeded"} and args.feedback_from_learning is not None:
        raise ValueError("Local arms cannot use physical --feedback-from-learning")
    if bool(args.feedback_from_local_learning) != (mode == "local_seeded"):
        raise ValueError(
            "--feedback-mode local_seeded requires --feedback-from-local-learning, "
            "and this seed is not permitted in other feedback modes"
        )
    if args.learner_mode == "reflective" and mode == "none":
        raise ValueError("Reflective Learner requires local or physical feedback visibility")

    reflector = None
    if args.learner_mode == "reflective":
        from agents.reflective_learner import ReflectiveConfig, ReflectiveLearner

        if not args.learner_model or not args.learner_base_url:
            raise ValueError("Set --learner-model and --learner-base-url for reflective mode")
        config = ReflectiveConfig(
            model=args.learner_model,
            base_url=args.learner_base_url,
            provider=args.learner_provider,
            seed=args.learner_seed,
            max_tokens=args.learner_max_tokens,
            timeout_seconds=args.learner_timeout_seconds,
            key_env=args.learner_api_key_env,
        )
        if args.execute:
            reflector = ReflectiveLearner(config)

    context = load_design_context(args.manifest, args.baseline_report)
    stages = list(EvaluationPolicy().enabled_stages)
    if args.technology_mapping:
        if args.liberty is None or not args.liberty.is_file():
            raise ValueError("Technology mapping requires an existing --liberty file")
        stages.append("technology_mapping")
    policy = EvaluationPolicy(enabled_stages=tuple(stages))
    initial_feedback = None
    local_seed = None
    if args.feedback_from_local_learning is not None:
        from agents.local_learning_replay import load_local_learning

        local_seed = load_local_learning(args.feedback_from_local_learning, context=context)
        initial_feedback = local_seed.feedback
    if args.feedback_from_learning is not None:
        from agents.physical_feedback import load_attached_feedback

        initial_feedback = load_attached_feedback(
            args.feedback_from_learning, context=context, output_dir=args.output_dir
        )
    from agents.run_designer import load_designer_kwargs

    designer_kwargs = load_designer_kwargs()
    inference_policy = designer_kwargs.get("inference_policy")
    coordinator = RTLOptCoordinator(
        campaign_id=args.campaign_id,
        context=context,
        policy=policy,
        output_dir=args.output_dir,
        testbench_top=args.testbench_top,
        success_marker=args.success_marker,
        liberty=str(args.liberty.resolve()) if args.liberty else None,
        max_iterations=args.max_iterations,
        novelty_guard=args.reject_cosmetic_duplicates,
        continue_after_inference_failure=(
            inference_policy.continue_after_failure if inference_policy is not None else False
        ),
        inference_policy_sha256=inference_policy.sha256 if inference_policy is not None else None,
    )
    print(f"Design: {context.design_id}, top: {context.top_module}")
    print(f"Campaign: {args.campaign_id}, maximum attempts: {args.max_iterations}")
    print(f"Evaluation stages: {', '.join(policy.enabled_stages)}")
    print(f"Feedback visibility: {mode}")
    print(f"Learner mode: {args.learner_mode}")
    print(f"Cosmetic duplicate guard: {args.reject_cosmetic_duplicates}")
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

    if reflector is not None and initial_feedback is not None:
        if local_seed is not None:
            evaluation_path = local_seed.evaluation_path
            evidence_root = local_seed.source_root
        else:
            from agents.schemas import LearningRecord

            # Physical feedback was hash-verified by load_attached_feedback.
            prior = LearningRecord.model_validate_json(
                args.feedback_from_learning.read_text(encoding="utf-8")
            )
            evidence_root = Path(args.output_dir)
            evaluation_path = (
                evidence_root
                / prior.candidate_id
                / "evaluations"
                / prior.evaluation_id
                / "evaluation.json"
            )
        initial_feedback = await asyncio.to_thread(
            reflector.refine,
            evaluation_path=evaluation_path,
            deterministic_feedback=initial_feedback,
            output_dir=evidence_root,
            campaign_id=args.campaign_id,
            phase="initial",
        )
        print("Initial feedback: LLM learning summary recorded; deterministic fallback available.")

    if local_seed is not None:
        # Reproducible audit link in the *new* campaign, not only the source
        # attempt directory. This does not embed raw feedback, RTL or secrets.
        args.output_dir.mkdir(parents=True, exist_ok=True)
        record_path = args.output_dir / f"{args.campaign_id}.initial_learning_seed.json"
        receipt_path = (
            local_seed.source_root
            / local_seed.candidate_id
            / "reflections"
            / f"{args.campaign_id}-initial.json"
        )
        receipt_ref = None
        if receipt_path.is_file():
            from agents.context import sha256_file

            receipt_ref = {"path": str(receipt_path), "sha256": sha256_file(receipt_path)}
        record = {
            "schema_version": "1.0",
            "mode": "SEEDED_LOCAL_FEEDBACK",
            "source_learning": {
                "path": str(local_seed.learning_path),
                "sha256": local_seed.learning_sha256,
            },
            "source_evaluation": {
                "path": str(local_seed.evaluation_path),
                "sha256": local_seed.evaluation_sha256,
            },
            "reflection_receipt": receipt_ref,
            "designer_feedback_sha256": hashlib.sha256(
                initial_feedback.encode("utf-8")
            ).hexdigest(),
        }
        with record_path.open("x", encoding="utf-8") as out:
            json.dump(record, out, sort_keys=True, indent=2)
            out.write("\n")
        print(f"Seeded local feedback receipt: {record_path}")

    # Imports are delayed so the non-executing validation path needs no Academy stack.
    from academy.exchange import LocalExchangeFactory
    from academy.manager import Manager

    from agents.designer import DesignerAgent
    from agents.evaluator import EvaluatorAgent
    from agents.learner import LearnerAgent

    physical_evaluations: dict[str, str] = {}

    async def after_local_evaluation(outcome):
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
            create_branch=args.physical_create_branch,
        )
        result = await asyncio.to_thread(PhysicalAutomation(config).run)
        physical_evaluations[outcome.proposal.candidate_id] = result["evaluation_id"]
        print(
            f"{outcome.proposal.candidate_id}: routed {result['physical_selection']}, "
            f"GitHub run {result['run_id']}, evaluation {result['evaluation_id']}"
        )
        return result["feedback_for_designer"]

    async def transform_feedback(outcome, feedback: str, physical: bool) -> str:
        if reflector is None:
            return feedback
        candidate_id = outcome.proposal.candidate_id
        if physical:
            evidence_id = physical_evaluations[candidate_id]
            from agents.physical_feedback import load_attached_feedback

            learning_path = (
                Path(args.output_dir) / candidate_id / "learning" / evidence_id / "learning.json"
            )
            verified_feedback = load_attached_feedback(
                learning_path, context=context, output_dir=args.output_dir
            )
            if verified_feedback != feedback:
                raise ValueError("Reflector received unverified physical feedback")
        else:
            evidence_id = outcome.evaluation.evaluation_id
        evaluation_path = (
            Path(args.output_dir) / candidate_id / "evaluations" / evidence_id / "evaluation.json"
        )
        return await asyncio.to_thread(
            reflector.refine,
            evaluation_path=evaluation_path,
            deterministic_feedback=feedback,
            output_dir=args.output_dir,
            campaign_id=args.campaign_id,
            phase="physical" if physical else "local",
        )

    with ThreadPoolExecutor() as executor:
        async with await Manager.from_exchange_factory(
            factory=LocalExchangeFactory(), executors=executor
        ) as manager:
            designer = await manager.launch(DesignerAgent(**designer_kwargs))
            evaluator = await manager.launch(EvaluatorAgent())
            learner = await manager.launch(LearnerAgent())
            outcomes = await coordinator.run_campaign(
                designer=designer,
                evaluator=evaluator,
                learner=learner,
                initial_feedback=initial_feedback,
                post_evaluation=after_local_evaluation if args.physical_auto else None,
                feedback_mode=mode,
                feedback_transform=transform_feedback if reflector is not None else None,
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

            failures = sum(item.disposition == "INFERENCE_FAILED" for item in outcomes)
            if failures and args.fail_on_inference_failure:
                raise SystemExit(
                    f"Campaign incomplete: {failures} recorded inference failure(s); "
                    "verified PPA evidence is preserved"
                )
            if outcomes and failures == len(outcomes):
                raise SystemExit("Campaign exhausted: all attempts failed during inference")


if __name__ == "__main__":
    asyncio.run(main())
