"""Real adapter wiring for the preregistered executor; never imported by dry-run.

Uses existing Academy Designer, deterministic Evaluator/Learner engines and
Coordinator-backed physical automation. All remote authorization is explicit.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agents.candidate_handoff import EVALUATABLE_STATUSES, build_evaluation_request
from agents.context import load_design_context
from agents.evaluation_engine import EvaluationEngine
from agents.inference.client import ChatSettings, OpenAICompatibleChat
from agents.inference.policy import InferencePolicy
from agents.learning_engine import LearningEngine
from agents.physical_automation import (
    GENERIC_WORKFLOW,
    PhysicalAutomation,
    PhysicalAutomationConfig,
)
from agents.physical_feedback import load_attached_feedback
from agents.physical_selection import classify_physical_evaluation
from agents.reflective_learner import ReflectiveConfig, ReflectiveLearner
from agents.rtl_novelty import cosmetic_fingerprint
from agents.schemas import CandidateProposal, EvaluationPolicy, EvaluationResult, LearningRecord
from research.collect import collect
from research.trial_executor import (
    BENCHES,
    ExecutionError,
    MeteredChat,
    TrialStore,
    _canonical,
    _hash,
    blocked_trial,
    digest,
    projection,
    read,
    readiness,
    usage,
)


def inference_key_env(role: str) -> str:
    """Select an approved credential variable without persisting its value."""
    names = {
        "designer": ("RTLOPT_LLM_API_KEY", "OPENROUTER_API_KEY"),
        "learner": ("RTLOPT_LEARNER_API_KEY", "RTLOPT_LLM_API_KEY", "OPENROUTER_API_KEY"),
    }[role]
    return next((name for name in names if os.environ.get(name)), names[0])


def inference_max_price(resources: dict, role: str) -> dict | None:
    pricing = resources.get("pricing")
    if pricing is None:
        return None
    prefix = "learner_" if role == "learner" else ""
    return {
        "prompt": pricing[prefix + "input_usd_per_million"],
        "completion": pricing[prefix + "output_usd_per_million"],
    }


def selected_feedback(
    arm: str, local: dict | None, physical: dict | None
) -> tuple[str | None, dict | None]:
    """Blinding happens here, before the Designer receives any previous evidence."""
    if arm == "single_shot":
        return None, None
    if arm == "local_feedback":
        selected = local
    elif arm == "physical_feedback":
        selected = physical
    else:
        raise ExecutionError("Unknown ablation arm")
    if selected is None:
        return None, None
    path = Path(selected["learning_path"])
    if digest(path) != selected["learning_sha256"]:
        raise ExecutionError("Feedback evidence was modified")
    lesson = LearningRecord.model_validate_json(path.read_text())
    for artifact in (lesson.evaluation, lesson.proposal):
        target = Path(artifact.path)
        if target.is_symlink() or digest(target) != artifact.sha256:
            raise ExecutionError("Learning source evidence changed")
    evaluation = EvaluationResult.model_validate_json(Path(lesson.evaluation.path).read_text())
    context = evaluation.request.design_context
    artifacts = [
        *evaluation.request.candidate.rtl_files,
        *evaluation.evidence,
        context.manifest,
        context.baseline_report,
        *context.golden_rtl_files,
        *context.testbenches,
    ]
    artifacts.extend(
        a for a in (context.specification, context.constraints, context.workload) if a is not None
    )
    for stage in evaluation.stages.values():
        artifacts.extend(stage.artifacts)
        if stage.log is not None:
            artifacts.append(stage.log)
    for artifact in artifacts:
        target = Path(artifact.path)
        if target.is_symlink() or digest(target) != artifact.sha256:
            raise ExecutionError("Learning evaluation artifact changed")
    if (
        lesson.candidate_id != evaluation.candidate_id
        or lesson.evaluation_id != evaluation.evaluation_id
        or lesson.evaluation_status != evaluation.overall_status
        or lesson.formal_status != evaluation.formal_equivalence.status
        or lesson.stage_statuses != {k: v.status for k, v in evaluation.stages.items()}
    ):
        raise ExecutionError("Learning source evaluation mismatch")
    if arm == "physical_feedback":
        if classify_physical_evaluation(evaluation).status not in {
            "IMPROVEMENT",
            "TRADEOFF",
            "NO_GAIN",
        }:
            raise ExecutionError("Physical feedback requires eligible post-route evidence")
        verified = load_attached_feedback(
            path,
            context=evaluation.request.design_context,
            output_dir=Path(lesson.proposal.path).parent.parent,
        )
        if verified != lesson.feedback_for_designer:
            raise ExecutionError("Physical feedback attachment mismatch")
    elif (
        evaluation.stages.get("physical_ppa") and evaluation.stages["physical_ppa"].status == "PASS"
    ):
        raise ExecutionError("Local arm cannot receive physical measurements")
    feedback = lesson.feedback_for_designer
    source = path
    if "feedback_path" in selected:
        # Reflective strategies can add hypotheses, never alter tool verdicts.
        # Verify both the deterministic LearningRecord and the GLM receipt.
        source = Path(selected["feedback_path"])
        receipt_path = Path(selected["reflection_receipt_path"])
        if (
            source.is_symlink()
            or receipt_path.is_symlink()
            or not source.is_file()
            or not receipt_path.is_file()
            or digest(source) != selected["feedback_sha256"]
            or digest(receipt_path) != selected["reflection_receipt_sha256"]
        ):
            raise ExecutionError("Reflective feedback or audit receipt was modified")
        receipt = read(receipt_path)
        feedback = source.read_text(encoding="utf-8")
        from agents.inference.client import sha256_text

        if (
            receipt.get("status") not in {"REFLECTION_ACCEPTED", "FALLBACK_DETERMINISTIC"}
            or receipt.get("feedback_sha256") != sha256_text(feedback)
            or receipt.get("deterministic_feedback_sha256")
            != sha256_text(lesson.feedback_for_designer)
            or receipt.get("evaluation_sha256") != digest(Path(lesson.evaluation.path))
            or receipt.get("candidate_sha256") != evaluation.request.candidate.rtl_files[0].sha256
            or selected.get("learner_model") != receipt.get("model_requested")
        ):
            raise ExecutionError("Reflective strategy does not bind to verified evidence")
        if (
            arm == "local_feedback"
            and receipt.get("outcome_evidence", {}).get("stage_statuses", {}).get("physical_ppa")
            == "PASS"
        ):
            raise ExecutionError("Local feedback leaked physical measurement")
    return feedback, {"path": str(source), "sha256": digest(source)}


class LiveOperations:
    def __init__(self, repo, output, task, design, inference, resources, store, learner=None):
        self.repo, self.output, self.task, self.design = repo, output, task, design
        self.inference, self.resources, self.store = inference, resources, store
        self.learner = learner
        self.is_experiment_d = (
            resources.get("authorization", {}).get("experiment_id")
            == "dac-sonnet46-glm53-four-design-v2"
        )
        self.capture_openrouter_cost = self.is_experiment_d
        self.cohort_inference_cap_usd = (
            resources["authorization"]["max_inference_usd"]
            if resources.get("authorization", {}).get("provider_enforced_lifetime_inference_cap") is True
            else None
        )
        baseline = Path(resources["benchmarks"][task["design_id"]]["baseline_report"])
        self.baseline = baseline if baseline.is_absolute() else repo / baseline
        self.context = load_design_context(repo / design["manifest"], self.baseline)
        self.top, self.marker = BENCHES[task["design_id"]]
        # The Learner reflection is an independently metered model stage.
        stages = 4 if learner is not None else 3
        self.stage_wall = task["max_eda_wall_seconds"] / (task["max_attempts"] * stages)

    def generate(self, root: Path, feedback: str | None):
        from academy.exchange import LocalExchangeFactory
        from academy.manager import Manager

        from agents.designer import DesignerAgent

        schedules = {
            "default": (self.inference["max_output_tokens"],),
            "hypothesis": (self.inference["max_hypothesis_tokens"],),
        }
        policy = InferencePolicy(
            max(max(v) for v in schedules.values()), schedules, True, _hash(_canonical(schedules))
        )
        designer = DesignerAgent(
            model=self.task["model"],
            provider="openai_compatible",
            base_url=self.inference["endpoint"],
            openrouter_provider=self.inference["provider"]
            if self.inference["backend"] == "openrouter"
            else None,
            temperature=self.inference["temperature"],
            seed=self.task["seed_requested"],
            max_tokens=self.inference["max_output_tokens"],
            hypothesis_max_tokens=self.inference["max_hypothesis_tokens"],
            inference_policy=policy,
            api_timeout_seconds=self.inference.get("api_timeout_seconds", 180),
            send_seed=self.inference.get("send_seed", True),
            api_key_env=inference_key_env("designer"),
        )
        settings = ChatSettings(
            model=designer.model,
            base_url=designer.base_url,
            key_env=designer.api_key_env,
            temperature=designer.temperature,
            seed=designer.seed,
            openrouter_provider=designer.openrouter_provider,
            timeout_seconds=designer.api_timeout_seconds,
            send_seed=self.inference.get("send_seed", True),
            capture_openrouter_cost=getattr(self, "capture_openrouter_cost", False),
            max_price=inference_max_price(getattr(self, "resources", {}), "designer"),
        )
        designer._api_client = MeteredChat(
            OpenAICompatibleChat(settings),
            self.store,
            role="designer",
            model=self.task["model"],
            cohort_inference_cap_usd=getattr(self, "cohort_inference_cap_usd", None),
        )

        async def generate():
            with ThreadPoolExecutor() as executor:
                async with await Manager.from_exchange_factory(
                    factory=LocalExchangeFactory(), executors=executor
                ) as manager:
                    handle = await manager.launch(designer)
                    return await handle.generate_verilog(
                        rtl_path=self.context.golden_rtl_files[0].path,
                        spec_path=self.context.specification.path,
                        report_path=str(self.baseline),
                        output_dir=str(root),
                        learner_feedback=feedback,
                    )

        result = asyncio.run(generate())
        paths = list(root.glob("*/proposal.json")) + list(root.glob("*/inference_failure.json"))
        for path in root.glob("*/*"):
            if path.is_file() and path.suffix in {".json", ".v", ".txt"} and path not in paths:
                paths.append(path)
        return result, paths

    def recover_generation(self, root: Path):
        proposals = list(root.glob("*/proposal.json"))
        failures = list(root.glob("*/inference_failure.json"))
        if len(proposals) + len(failures) != 1:
            return None
        path = (proposals + failures)[0]
        if path.is_symlink():
            raise ExecutionError("Recovered generation receipt is a symlink")
        result = read(path)
        if path.name == "proposal.json":
            proposal = CandidateProposal.model_validate(result)
            calls = path.parent / "inference_calls.json"
            metadata = path.parent / "run_metadata.json"
            # proposal.json is written before inference_calls/run_metadata.
            # A crash in that window is ambiguous and must not turn into an
            # apparently complete generation or another paid generation call.
            if not all(p.is_file() and not p.is_symlink() for p in (calls, metadata)):
                return None
            inference, provenance = read(calls), read(metadata)
            candidate = Path(proposal.rtl_path)
            if (
                candidate.is_symlink()
                or candidate.resolve() != (path.parent / "candidate.v").resolve()
                or digest(candidate) != proposal.candidate_sha256
                or proposal.parent_sha256 != self.context.golden_rtl_files[0].sha256
                or proposal.baseline_report_sha256 != self.context.baseline_report.sha256
                or proposal.spec_sha256 != self.context.specification.sha256
                or proposal.model != self.task["model"]
                or inference.get("candidate_sha256") != proposal.candidate_sha256
                or inference.get("candidate_id") != proposal.candidate_id
                or inference.get("requested_model") != proposal.model
                or inference.get("inference_complete") is not True
                or provenance.get("candidate_id") != proposal.candidate_id
                or provenance.get("inference_calls_sha256") != digest(calls)
            ):
                raise ExecutionError("Recovered generation differs from immutable provenance")
        return result, [p for p in path.parent.iterdir() if p.is_file()]

    def evaluate(self, proposal: Path, index: int):
        policy = self.local_policy()
        request, root = build_evaluation_request(
            proposal,
            context=self.context,
            policy=policy,
            campaign_id=self.task["trial_id"],
            evaluation_id=f"local-a{index:02d}",
        )
        result, path = EvaluationEngine().evaluate(
            request, candidate_root=root, testbench_top=self.top, success_marker=self.marker
        )
        if path is None:
            raise ExecutionError("Evaluation did not retain authoritative evidence")
        return {
            "evaluation_path": str(path),
            "overall_status": result.overall_status,
            "formal_status": result.formal_equivalence.status,
        }, [path, *[Path(r.path) for r in result.evidence]]

    def recover_evaluation(self, proposal: Path, index: int):
        path = proposal.parent / "evaluations" / f"local-a{index:02d}" / "evaluation.json"
        if not path.is_file():
            return None
        result = EvaluationResult.model_validate_json(path.read_text())
        request, _ = build_evaluation_request(
            proposal,
            context=self.context,
            policy=self.local_policy(),
            campaign_id=self.task["trial_id"],
            evaluation_id=f"local-a{index:02d}",
        )
        if result.request != request or result.evaluation_id != request.evaluation_id:
            raise ExecutionError("Recovered evaluation differs from frozen candidate/context")
        for artifact in (*result.evidence, *request.candidate.rtl_files):
            if digest(Path(artifact.path)) != artifact.sha256:
                raise ExecutionError("Recovered evaluation evidence changed")
        return {
            "evaluation_path": str(path),
            "overall_status": result.overall_status,
            "formal_status": result.formal_equivalence.status,
        }, [path, *[Path(r.path) for r in result.evidence]]

    def local_policy(self) -> EvaluationPolicy:
        """Require Yosys for D while preserving other cohorts' existing policy."""
        defaults = EvaluationPolicy()
        return defaults.model_copy(
            update={
                "total_timeout_seconds": self.stage_wall,
                "required_gates": (*defaults.required_gates, "generic_synthesis")
                if getattr(self, "is_experiment_d", False)
                else defaults.required_gates,
            }
        )

    def learn(self, proposal: Path, evaluation: Path):
        result = EvaluationResult.model_validate_json(evaluation.read_text())
        path = proposal.parent / "learning" / result.evaluation_id / "learning.json"
        if not path.exists():
            record, path = LearningEngine().learn(
                proposal_path=proposal, evaluation_path=evaluation, candidate_root=proposal.parent
            )
        else:
            record = LearningRecord.model_validate_json(path.read_text())
        return {
            "learning_path": str(path),
            "learning_sha256": digest(path),
            "evaluation_id": record.evaluation_id,
        }, [path]

    def reflect(self, proposal: Path, evaluation: Path, phase: str):
        """Apply a GLM strategy to deterministic evidence, never to verified verdicts."""
        if self.learner is None:
            raise ExecutionError("No preregistered Learner for this cohort")
        result = EvaluationResult.model_validate_json(evaluation.read_text())
        lesson_path = proposal.parent / "learning" / result.evaluation_id / "learning.json"
        lesson = LearningRecord.model_validate_json(lesson_path.read_text())
        if lesson.evaluation_id != result.evaluation_id:
            raise ExecutionError("Reflective source LearningRecord mismatch")
        config = ReflectiveConfig(
            model=self.learner["model"],
            base_url=self.learner["endpoint"],
            provider=self.learner["provider"],
            seed=self.task["seed_requested"],
            max_tokens=self.learner["max_output_tokens"],
            timeout_seconds=self.learner["api_timeout_seconds"],
            key_env=inference_key_env("learner"),
            send_seed=self.learner.get("send_seed", True),
        )
        settings = ChatSettings(
            model=config.model,
            base_url=config.base_url,
            key_env=config.key_env,
            openrouter_provider=config.provider,
            temperature=0.0,
            seed=config.seed,
            timeout_seconds=config.timeout_seconds,
            send_seed=config.send_seed,
            capture_openrouter_cost=getattr(self, "capture_openrouter_cost", False),
            max_price=inference_max_price(getattr(self, "resources", {}), "learner"),
        )
        chat = MeteredChat(
            OpenAICompatibleChat(settings),
            self.store,
            role="learner",
            model=config.model,
            cohort_inference_cap_usd=getattr(self, "cohort_inference_cap_usd", None),
        )
        refined = ReflectiveLearner(config, chat=chat).refine(
            evaluation_path=evaluation,
            deterministic_feedback=lesson.feedback_for_designer,
            output_dir=proposal.parent.parent,
            campaign_id=self.task["trial_id"],
            phase=phase,
        )
        receipt = proposal.parent / "reflections" / f"{self.task['trial_id']}-{phase}.json"
        feedback = receipt.with_suffix(".txt")
        if not receipt.is_file():
            raise ExecutionError("Learner did not retain its immutable audit receipt")
        feedback.parent.mkdir(parents=True, exist_ok=True)
        with feedback.open("x", encoding="utf-8") as stream:
            stream.write(refined)
            stream.flush()
        outcome = self.recover_reflection(proposal, evaluation, phase)
        if outcome is None:
            raise ExecutionError("Learner receipt did not bind to new feedback bytes")
        return outcome

    def recover_reflection(self, proposal: Path, evaluation: Path, phase: str):
        """Never repeat an uncertain paid model call on interrupted resume."""
        result = EvaluationResult.model_validate_json(evaluation.read_text())
        lesson_path = proposal.parent / "learning" / result.evaluation_id / "learning.json"
        receipt = proposal.parent / "reflections" / f"{self.task['trial_id']}-{phase}.json"
        feedback = receipt.with_suffix(".txt")
        if not all(p.is_file() and not p.is_symlink() for p in (lesson_path, receipt, feedback)):
            return None
        evidence = read(receipt)
        lesson = LearningRecord.model_validate_json(lesson_path.read_text())
        from agents.inference.client import sha256_text

        if (
            evidence.get("evaluation_sha256") != digest(evaluation)
            or evidence.get("deterministic_feedback_sha256")
            != sha256_text(lesson.feedback_for_designer)
            or evidence.get("feedback_sha256") != sha256_text(feedback.read_text(encoding="utf-8"))
            or evidence.get("model_requested") != self.learner["model"]
            or evidence.get("provider_requested") != self.learner["provider"]
        ):
            raise ExecutionError("Reflected feedback receipt failed recovery validation")
        return {
            "learning_path": str(lesson_path),
            "learning_sha256": digest(lesson_path),
            "evaluation_id": result.evaluation_id,
            "feedback_path": str(feedback),
            "feedback_sha256": digest(feedback),
            "reflection_receipt_path": str(receipt),
            "reflection_receipt_sha256": digest(receipt),
            "learner_model": self.learner["model"],
            "reflection_status": evidence["status"],
        }, [lesson_path, receipt, feedback]

    def physical(self, proposal: Path):
        settings = self.resources["execution"]
        config = PhysicalAutomationConfig(
            repo_root=self.repo,
            proposal=proposal,
            manifest=self.repo / self.design["manifest"],
            baseline_report=self.baseline,
            pins=self.repo / self.design["physical_profile"],
            output_dir=proposal.parent.parent,
            artifact_dir=self.output / "raw/physical_artifacts",
            github_repo=settings["github_repo"],
            branch=settings["physical_branch"],
            campaign_id=self.task["trial_id"] + "-physical",
            testbench_top=self.top,
            success_marker=self.marker,
            timeout_seconds=self.stage_wall,
            allow_push=True,
            workflow=GENERIC_WORKFLOW,
        )
        automation = PhysicalAutomation(config)
        result = automation.run()
        path = proposal.parent / "evaluations" / result["evaluation_id"] / "evaluation.json"
        comparison = (
            config.artifact_dir / str(result["run_id"]) / "physical-evidence/comparison.json"
        )
        result.update(
            evaluation_path=str(path),
            comparison_path=str(comparison),
            learning_sha256=digest(Path(result["learning_path"])),
        )
        return result, [
            path,
            comparison,
            Path(result["learning_path"]),
            Path(result["session_path"]),
        ]

    def recover_physical(self, proposal: Path):
        """Resume only a previously recorded remote run; never dispatch on ambiguity.

        A trial INTENT can survive a crash before PhysicalAutomation has saved
        its own session. Invoking physical() in that state would dispatch a
        second GitHub Actions run. Refuse recovery until an operator reconciles
        the original run ID in the pinned physical automation session.
        """
        session_path = (
            proposal.parent
            / "physical_automation"
            / (self.task["trial_id"] + "-physical")
            / "session.json"
        )
        if session_path.is_symlink() or not session_path.is_file():
            raise ExecutionError(
                "Ambiguous physical intent: no saved remote run ID; manual reconciliation required"
            )
        try:
            session = json.loads(session_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ExecutionError("Invalid persisted physical session") from exc
        if not isinstance(session, dict) or session.get("stage") not in {
            "DISPATCHED",
            "SUCCEEDED",
            "DOWNLOADED",
            "REPLAYED",
            "ATTACHED",
        }:
            raise ExecutionError(
                "Ambiguous physical dispatch state; do not submit another physical run"
            )
        if (
            type(session.get("run_id")) is not int
            or session["run_id"] <= 0
            or not isinstance(session.get("published_sha"), str)
            or not session["published_sha"]
        ):
            raise ExecutionError("Physical recovery requires a recorded run ID and revision")
        # PhysicalAutomation.run validates the saved input digest, exact GitHub
        # run/commit, artifacts and provenance before it returns a receipt.
        # At DISPATCHED or later it cannot dispatch a new run.
        return self.physical(proposal)


def execute_trial(
    store: TrialStore, operations, *, origin="NEW_PREREGISTERED_TRIAL", resource_sha256=None
) -> dict:
    """Execute stages once; partial stages need authoritative reconciliation."""
    task = store.task
    result = blocked_trial(task, [])
    result.update(status="INCOMPLETE", evidence_origin=origin)
    local = physical = None
    fingerprints = set()
    used_runs = set()
    attempts = []

    def stage(key, operation, reconcile=None):
        existing = store.receipt(key)
        if existing is not None:
            return existing
        # Persist wall admission before any expensive effect. An interrupted
        # stage retains its full reservation; resume cannot reset its budget.
        if not any(
            e["event"] == "WALL_RESERVED" and e["payload"]["key"] == key for e in store.events
        ):
            reserved = sum(
                e["payload"]["seconds"] for e in store.events if e["event"] == "WALL_RESERVED"
            )
            allocation = 0 if key.endswith(":learn") else operations.stage_wall
            if reserved + allocation > task["max_eda_wall_seconds"] + 1e-9:
                raise ExecutionError("Trial execution wall budget exhausted")
            store.append("WALL_RESERVED", key=key, seconds=allocation)
        started = time.monotonic()
        try:
            return store.stage(key, operation, reconcile)
        finally:
            elapsed = time.monotonic() - started
            store.append("STAGE_OBSERVED", key=key, elapsed_seconds=elapsed)
            if elapsed > operations.stage_wall:
                raise ExecutionError("Stage exceeded allocated wall-time budget")

    with store.exclusive():
        try:
            store.verify()
            if resource_sha256 is not None:
                prior = [e for e in store.events if e["event"] == "RESOURCE_CONFIG"]
                if prior and prior[0]["payload"]["sha256"] != resource_sha256:
                    raise ExecutionError("Authorized runtime resources changed")
                if not prior:
                    store.append("RESOURCE_CONFIG", sha256=resource_sha256)
            for index in range(1, task["max_attempts"] + 1):
                root = store.root / "work" / task["trial_id"] / f"a{index:02d}"
                feedback, ref = selected_feedback(task["arm"], local, physical)
                row = {
                    "attempt": index,
                    "generation_status": "INTERRUPTED_OR_FAILED",
                    "feedback_sha256": _hash(feedback.encode()) if feedback else None,
                    "feedback_source": ref,
                    "physical_selection": None,
                }
                attempts.append(row)
                generated = stage(
                    f"{index}:generate",
                    lambda: operations.generate(root, feedback),
                    lambda: operations.recover_generation(root),
                )
                row["generation_status"] = generated["status"]
                if generated["status"] == "INFERENCE_FAILED":
                    row["error_code"] = generated.get("error_code")
                    continue
                proposal = CandidateProposal.model_validate(generated)
                if proposal.learning_feedback_sha256 != row["feedback_sha256"]:
                    raise ExecutionError("Designer did not bind supplied feedback")
                if proposal.model != task["model"]:
                    raise ExecutionError("Designer model substitution")
                path = Path(proposal.rtl_path).parent / "proposal.json"
                row["proposal_path"] = str(path)
                fingerprint = cosmetic_fingerprint(Path(proposal.rtl_path).read_text())
                row["cosmetic_repeat"] = fingerprint in fingerprints
                fingerprints.add(fingerprint)
                if proposal.status not in EVALUATABLE_STATUSES or row["cosmetic_repeat"]:
                    continue
                evaluated = stage(
                    f"{index}:evaluate",
                    lambda: operations.evaluate(path, index),
                    lambda: operations.recover_evaluation(path, index),
                )
                row.update(evaluated)
                local = stage(
                    f"{index}:learn",
                    lambda: operations.learn(path, Path(evaluated["evaluation_path"])),
                    lambda: operations.learn(path, Path(evaluated["evaluation_path"])),
                )
                if (
                    getattr(operations, "learner", None) is not None
                    and task["arm"] == "local_feedback"
                    and index < task["max_attempts"]
                ):
                    local = stage(
                        f"{index}:reflect_local",
                        lambda: operations.reflect(
                            path, Path(evaluated["evaluation_path"]), f"local-a{index:02d}"
                        ),
                        lambda: operations.recover_reflection(
                            path, Path(evaluated["evaluation_path"]), f"local-a{index:02d}"
                        ),
                    )
                if (
                    evaluated["overall_status"] != "VERIFIED"
                    or evaluated["formal_status"] != "PROVED"
                ):
                    continue
                # An INTENT consumes scoring budget even if a run fails or is ambiguous.
                key = f"{index}:physical"
                reservations = sum(
                    e["event"] == "INTENT" and e["payload"]["key"].endswith(":physical")
                    for e in store.events
                )
                pending = any(
                    e["event"] == "INTENT" and e["payload"]["key"] == key for e in store.events
                )
                if reservations >= task["max_physical_runs_for_scoring"] and not pending:
                    continue
                physical = stage(
                    key,
                    lambda: operations.physical(path),
                    lambda: operations.recover_physical(path),
                )
                run = str(physical["run_id"])
                if run in used_runs:
                    raise ExecutionError("Replayed physical run is not independent")
                # Reject cross-trial reuse before generating any next proposal.
                for other in (store.root / "raw/executor").glob("*/events.jsonl"):
                    if other == store.path:
                        continue
                    if any(
                        e.get("event") == "DONE"
                        and str(e.get("payload", {}).get("result", {}).get("run_id")) == run
                        for e in map(json.loads, other.read_text().splitlines())
                    ):
                        raise ExecutionError("Physical run reused by another trial")
                registry = store.root / "raw/physical_run_ids" / f"{run}.json"
                claim = {"trial_id": task["trial_id"], "attempt": index}
                if not run.isdecimal():
                    raise ExecutionError("Invalid physical run identifier")
                from research.trial_executor import write_new

                try:
                    write_new(registry, claim)
                except FileExistsError:
                    if read(registry) != claim:
                        raise ExecutionError("Physical run already belongs to another observation")
                used_runs.add(run)
                row["physical_selection"] = physical["physical_selection"]
                row["physical_run_id"] = run
                if (
                    getattr(operations, "learner", None) is not None
                    and task["arm"] == "physical_feedback"
                    and index < task["max_attempts"]
                ):
                    physical_reflection = stage(
                        f"{index}:reflect_physical",
                        lambda: operations.reflect(
                            path, Path(physical["evaluation_path"]), f"physical-a{index:02d}"
                        ),
                        lambda: operations.recover_reflection(
                            path, Path(physical["evaluation_path"]), f"physical-a{index:02d}"
                        ),
                    )
                    physical = {**physical, **physical_reflection}
                if origin == "NEW_PREREGISTERED_TRIAL":
                    collected = collect(
                        evaluation=Path(physical["evaluation_path"]),
                        comparison=Path(physical["comparison_path"]),
                        inference_calls=path.parent / "inference_calls.json",
                        run_metadata=path.parent / "run_metadata.json",
                        trial_id=f"{task['trial_id']}-a{index:02d}",
                        split=task["split"],
                        method=task["arm"],
                    )
                    row["collected_evidence"] = collected
            result["status"] = "COMPLETED"
        except Exception as exc:
            # Preserve reserved calls and partial evidence for every ordinary failure.
            # KeyboardInterrupt/SystemExit still leave an intent for explicit resume.
            # Do not serialize arbitrary provider exceptions, which can contain
            # request headers. ExecutionError messages are controlled locally.
            detail = str(exc) if isinstance(exc, ExecutionError) else None
            store.append("STOPPED", reason_type=type(exc).__name__, detail=detail)
            result["blockers"] = [type(exc).__name__ + (f":{detail}" if detail else "")]
        try:
            result.update(usage(store))
        except ExecutionError as exc:
            result.update(
                status="INVALID_EVIDENCE",
                blockers=[type(exc).__name__],
                budget_audited=False,
                model_usage_audited=False,
                measured_cost_usd=None,
                total_tokens=None,
            )
        result["attempts"] = attempts
        result["attempts_consumed"] = sum(
            e["event"] == "INTENT" and e["payload"]["key"].endswith(":generate")
            for e in store.events
        )
        result["observed_execution_wall_seconds"] = sum(
            e["payload"]["elapsed_seconds"] for e in store.events if e["event"] == "STAGE_OBSERVED"
        )
        result["reserved_execution_wall_seconds"] = sum(
            e["payload"]["seconds"] for e in store.events if e["event"] == "WALL_RESERVED"
        )
        result["physical_scoring_runs"] = len(used_runs)
        result["physical_runs_reserved"] = sum(
            e["event"] == "INTENT" and e["payload"]["key"].endswith(":physical")
            for e in store.events
        )
        # Lack of an eligible prior physical result is a legitimate trial failure,
        # not a reason to exclude that trial and bias the success denominator.
        lineage = result["status"] == "COMPLETED"
        handoffs = sum(bool(r["attempt"] > 1 and r.get("feedback_source")) for r in attempts)
        result["feedback_lineage_audited"] = bool(lineage)
        result["physical_feedback_handoffs"] = handoffs if task["arm"] == "physical_feedback" else 0
        result["physical_feedback_demonstrated"] = (
            task["arm"] == "physical_feedback" and handoffs > 0
        )
        result["confirmatory_eligible"] = (
            origin == "NEW_PREREGISTERED_TRIAL"
            and result["status"] == "COMPLETED"
            and result["budget_audited"]
            and lineage
        )
        result["any_verified_ppa_improvement"] = (
            any(r["physical_selection"] == "IMPROVEMENT" for r in attempts)
            if result["confirmatory_eligible"]
            else None
        )
        result["ledger_sha256"] = digest(store.path) if store.path.exists() else None
        projection(store.root / "trials" / f"{task['trial_id']}.json", result)
    return result


def execute_trials(repo, output, schedule, resources, *, selected_design=None):
    # Never trust an operator-written TOML boolean alone for a budget override.
    # Independently verify the provider's lifetime key cap at actual execution.
    if resources.get("authorization", {}).get("provider_enforced_lifetime_inference_cap") is True:
        from research.live_resource_config import verify_capped_openrouter_key

        if schedule["experiment_id"] != "dac-sonnet46-glm53-four-design-v2":
            raise ExecutionError("External key cap override is restricted to Experiment D")
        verify_capped_openrouter_key(resources["authorization"]["max_inference_usd"])
    ready = readiness(repo, schedule, resources)
    designs = {d["id"]: d for d in schedule["immutable_inputs"]["benchmarks"]}
    allowed = {d["design_id"] for d in ready["designs"] if not d["blockers"]}
    for task in schedule["tasks"]:
        if selected_design and task["design_id"] != selected_design:
            continue
        if task["design_id"] not in allowed:
            continue
        try:
            store = TrialStore(output, task, schedule["input_fingerprint_sha256"])
        except (OSError, ValueError, KeyError) as exc:
            invalid = blocked_trial(task, ["LEDGER_INTEGRITY:" + type(exc).__name__])
            invalid["status"] = "INVALID_EVIDENCE"
            projection(output / "trials" / f"{task['trial_id']}.json", invalid)
            continue
        config_hash = _hash(_canonical(resources))
        operations = LiveOperations(
            repo,
            output,
            task,
            designs[task["design_id"]],
            schedule["immutable_inputs"]["inference"],
            resources,
            store,
            learner=schedule["immutable_inputs"].get("learner"),
        )
        execute_trial(store, operations, resource_sha256=config_hash)
