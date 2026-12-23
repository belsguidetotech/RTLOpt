"""Prepare a local reference and run isolated, bounded RTLRecipe trials."""

import argparse
import asyncio
import fcntl
import json
import os
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from academy.exchange import LocalExchangeFactory
from academy.manager import Manager

from agents.autonomous_baseline import prepare_reference
from agents.context import (
    artifact_ref,
    load_design_context,
    optimization_target,
    optional_artifact_ref,
)
from agents.coordinator import IterationOutcome, RTLOptCoordinator
from agents.correctness_guidance import reference_contract
from agents.designer import DesignerAgent
from agents.evaluation_engine import _write_json
from agents.evaluator import EvaluatorAgent
from agents.formal_diagnostics import trace_excerpt
from agents.inference.client import sha256_text
from agents.learner import LearnerAgent
from agents.learning_engine import unscored_attempt_feedback
from agents.optimization_experience import experience_bundle, summarize_measurements
from agents.physical_automation import (
    PhysicalAutomation,
    PhysicalAutomationConfig,
    PhysicalRunFailed,
)
from agents.provenance import REPO_ROOT, git_commit
from agents.reflective_learner import ReflectiveConfig, ReflectiveLearner
from agents.run_designer import load_designer_kwargs, load_learner_kwargs
from agents.schemas import (
    ArtifactRef,
    BaselineReport,
    DesignContext,
    EvaluationPolicy,
    ExperimentResult,
    ExperimentSettings,
)
from agents.toolchain_preflight import TOOLS, run_preflight, save_snapshot
from rtlbaseline.backends.base import get_tool_version
from rtlbaseline.backends.physical_profiles import PHYSICAL_DIRECTIONS
from rtlbaseline.config import load_design
from rtlbaseline.native_pilot import validate_pilot
from rtlbaseline.runner import run_baseline
from scripts.physical.ppa_report import markdown, validate
from scripts.physical.verify_candidate import validate_design_contract

GATES = ("compilation", "functional_simulation", "generic_synthesis")


def _read_ref(ref: ArtifactRef) -> Path:
    path = Path(ref.path)
    if path.is_symlink() or artifact_ref(path) != ref:
        raise ValueError(f"Evidence bytes changed: {path}")
    return path


def _experience_record(outcome, receipt_path, report, root, *, include_rtl, failure_log_chars=4096):
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("status") != "REFLECTION_ACCEPTED":
        raise ValueError("Experience requires accepted reflection")
    return _experience_observation(
        outcome,
        receipt,
        report,
        root,
        include_rtl=include_rtl,
        failure_log_chars=failure_log_chars,
    )


def _experience_observation(outcome, evidence, report, root, *, include_rtl, failure_log_chars):
    """Shared observation schema. Deterministic controls provide no LLM strategy."""
    proposal = outcome.proposal
    path = _read_ref(ArtifactRef(path=proposal.rtl_path, sha256=proposal.candidate_sha256))
    if not path.is_relative_to(root / proposal.candidate_id):
        raise ValueError("Experience candidate escapes its attempt directory")
    evaluation = outcome.evaluation
    record = {
        "candidate_id": proposal.candidate_id,
        "candidate_sha256": proposal.candidate_sha256,
        "hypothesis_unverified": proposal.hypothesis,
        "disposition": outcome.disposition,
        "reason": outcome.reason,
        "evaluation_status": evaluation.overall_status if evaluation else None,
        "formal_status": evaluation.formal_equivalence.status if evaluation else None,
        "stages": {name: stage.status for name, stage in evaluation.stages.items()}
        if evaluation
        else {},
        "strategy_unverified": evidence.get("strategy"),
        "physical_metrics": report["metrics"] if report else None,
        "physical_evidence_level": report["evidence_level"] if report else None,
        "physical_failure": evidence.get("physical_failure"),
    }
    if include_rtl:
        if evaluation and evaluation.formal_equivalence.counterexample:
            record["formal_diagnostic"] = trace_excerpt(
                evaluation.formal_equivalence.counterexample,
                root / proposal.candidate_id,
                max_chars=failure_log_chars,
            )
        record["rtl"] = path.read_text(encoding="utf-8")
        if evaluation:
            failures = {}
            for name, stage in evaluation.stages.items():
                if stage.status != "PASS" and stage.log is not None:
                    log = _read_ref(stage.log)
                    if not log.is_relative_to(root / proposal.candidate_id):
                        raise ValueError("Experience log escapes its attempt directory")
                    failures[name] = log.read_text(encoding="utf-8", errors="replace")[
                        -failure_log_chars:
                    ]
            record["failure_log_tails"] = failures
    return record


def _load_historical_experience(settings):
    """Opt-in reuse only. Historical results never enter current measurement selection."""
    history = []
    for source in settings.experience_sources:
        result_file = _read_ref(source)
        prior = ExperimentResult.model_validate_json(result_file.read_bytes())
        if prior.schema_version == "rtlrecipe.result.v2" and prior.campaign_status != "COMPLETE":
            raise ValueError("Historical experience must come from a completed campaign")
        if prior.stop_reason != "BUDGET_EXHAUSTED":
            raise ValueError("Historical experience requires a completed fixed-budget campaign")
        old = ExperimentSettings.model_validate_json(_read_ref(prior.experiment).read_bytes())

        def design_identity(design):
            return (
                design.design_id,
                design.top_module,
                design.manifest.sha256,
                tuple(ref.sha256 for ref in design.golden_rtl_files),
                tuple(ref.sha256 for ref in design.testbenches),
                design.specification.sha256 if design.specification else None,
            )

        if (
            design_identity(old.design) != design_identity(settings.design)
            or old.testbench_top != settings.testbench_top
            or old.success_marker != settings.success_marker
            or old.physical is None
            or settings.physical is None
            or old.physical["contract"] != settings.physical["contract"]
            or old.policy != settings.policy
        ):
            raise ValueError("Historical experience inputs, policy or physical contract differ")
        ledger = _read_ref(prior.ledger)
        evidence = {ref.sha256: _read_ref(ref) for ref in prior.evidence}
        completed = {}
        reflected = set()
        for line in ledger.read_text().splitlines():
            event = json.loads(line)
            if event["event"] == "COMPLETED":
                completed[event["candidate_id"]] = RTLOptCoordinator.read_outcome(event)
            elif event["event"] == "REFLECTED":
                cid = event["candidate_id"]
                if cid in reflected:
                    raise ValueError("Duplicate historical reflection")
                reflected.add(cid)
                outcome = completed[cid]
                reflection_ref = ArtifactRef.model_validate(event["reflection"])
                receipt = _read_ref(reflection_ref)
                data = json.loads(receipt.read_text())
                if data.get("feedback_sha256") != event["feedback_sha256"]:
                    raise ValueError("Historical reflection differs from ledger")
                digest = data.get("physical_result_sha256")
                report = (
                    validate(
                        json.loads(evidence[digest].read_text()),
                        {
                            "candidate_rtl_sha256": outcome.proposal.candidate_sha256,
                            "golden_rtl_sha256": optimization_target(old.design).sha256,
                            "design_manifest_sha256": old.design.manifest.sha256,
                            "design_id": old.design.design_id,
                        },
                    )
                    if digest
                    else None
                )
                history.append(
                    {
                        "historical_campaign": prior.campaign_id,
                        "historical_runtime_revision": old.runtime_revision,
                        "prior_result_sha256": source.sha256,
                        **_experience_record(
                            outcome, receipt, report, result_file.parent, include_rtl=False
                        ),
                    }
                )
        if not len(reflected) == len(completed) == old.attempt_budget == prior.attempts_started:
            raise ValueError("Historical campaign did not complete all required reflections")
    return history


def _source_identity() -> dict[str, str]:
    files = [REPO_ROOT / name for name in ("pyproject.toml", "uv.lock", ".python-version")]
    for folder in ("agents", "rtlbaseline", "scripts", "configs/inference", ".github/workflows"):
        files.extend(
            path
            for path in (REPO_ROOT / folder).rglob("*")
            if path.suffix in {".py", ".sh", ".tcl", ".yaml", ".yml"}
        )
    return {str(path.relative_to(REPO_ROOT)): artifact_ref(path).sha256 for path in sorted(files)}


def _disjoint_output(output: Path, manifest: Path) -> Path:
    root = output.resolve()
    design = manifest.resolve().parent
    if root.is_relative_to(design) or design.is_relative_to(root):
        raise ValueError("Output and frozen design directories must be disjoint")
    return root


def _validate_design(manifest: Path) -> None:
    design = load_design(manifest)
    if (
        (len(design.rtl_files) != 1 and design.bundle is None)
        or len(design.testbenches) != 1
        or design.specification is None
    ):
        raise ValueError(
            "Supply a standalone RTL or pinned bundle, one independent oracle and a spec"
        )


def _admit_baseline(
    context: DesignContext, *, testbench_top: str, success_marker: str
) -> BaselineReport:
    baseline = BaselineReport.model_validate_json(_read_ref(context.baseline_report).read_bytes())
    refs = {
        "manifest": context.manifest,
        "rtl_files": context.golden_rtl_files,
        "testbenches": context.testbenches,
        "specification": context.specification,
        "constraints": context.constraints,
        "workload": context.workload,
    }
    for name, expected in refs.items():
        if isinstance(expected, tuple):
            expected = [ref.model_dump(mode="json") for ref in expected]
        elif expected is not None:
            expected = expected.model_dump(mode="json")
        if baseline.design.get(name) != expected:
            raise ValueError(f"Baseline does not bind the current {name}")
    sim = baseline.functional_validation.get("testbench_result", {})
    design = load_design(context.manifest.path)
    provenance = validate_pilot(
        design.manifest_path, testbench_top=testbench_top, success_marker=success_marker
    )
    if provenance is not None and sim.get("native_pilot_provenance") != provenance:
        raise ValueError("Baseline does not bind the reviewed native pilot provenance")
    if design.bundle is not None and baseline.design.get("bundle", {}).get("input_sha256") != dict(
        design.bundle.pins
    ):
        raise ValueError("Baseline does not bind frozen bundle inputs")
    if design.testbench_dependencies:
        expected = {
            str(path.relative_to(design.manifest_path.parent)): digest
            for path, digest in design.testbench_dependencies
        }
        if sim.get("oracle_dependencies") != expected:
            raise ValueError("Baseline does not bind frozen testbench dependencies")
    if (
        baseline.compilation.get("status") != "PASS"
        or baseline.generic_synthesis.get("status") != "PASS"
        or baseline.functional_validation.get("status") != "PASS"
        or sim.get("testbench", {}).get("top_module") != testbench_top
        or sim.get("success_marker") != success_marker
        or sim.get("success_marker_found") is not True
    ):
        raise ValueError("Baseline must pass compilation, the configured oracle and synthesis")
    return baseline


def _verified(outcome: IterationOutcome) -> bool:
    evaluation = outcome.evaluation
    return (
        evaluation is not None
        and evaluation.overall_status in {"VERIFIED", "ELIGIBLE"}
        and evaluation.formal_equivalence.status == "PROVED"
        and all(
            evaluation.stages.get(name) and evaluation.stages[name].status == "PASS"
            for name in GATES
        )
    )


def _same_record(path: Path, expected: ExperimentSettings) -> ArtifactRef:
    if path.is_symlink():
        raise ValueError(f"Experiment may not be a symlink: {path}")
    if path.exists():
        saved = ExperimentSettings.model_validate_json(path.read_bytes())
        if saved != expected:
            raise ValueError(
                "Trial source, inputs or settings changed. Start a new output directory."
            )
        return artifact_ref(path)
    if any(path.parent.glob("*.jsonl")):
        raise ValueError("Historical ledgers require their original runtime and settings")
    return _write_json(path, expected.model_dump(mode="json"))


async def _trial(
    settings: ExperimentSettings,
    root: Path,
    designer_kwargs: dict,
    physical_options: dict,
    adopt_run_id: int | None,
) -> ExperimentResult:
    root.mkdir(parents=True, exist_ok=True)
    if root.is_symlink():
        raise ValueError(f"Trial directory is a symlink: {root}")
    with (root / ".trial.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return await _locked_trial(settings, root, designer_kwargs, physical_options, adopt_run_id)


async def _locked_trial(
    settings: ExperimentSettings,
    root: Path,
    designer_kwargs: dict,
    physical_options: dict,
    adopt_run_id: int | None,
) -> ExperimentResult:
    research = settings.model.get("research_ablation")
    if research and (root / "experiment.json").exists():
        raise ValueError(
            "Ablation trial already started; preserve the incomplete or complete evidence"
        )
    contract = settings.behavioral_contract
    if contract is not None:
        if contract != reference_contract(settings.design):
            raise ValueError("Experiment behavioral contract differs from frozen inputs")
        contract.validate_current()
    experiment = _same_record(root / "experiment.json", settings)
    result_path = root / ("ablation_result.json" if research else "result.json")
    if result_path.exists():
        result = ExperimentResult.model_validate_json(result_path.read_bytes())
        if result.experiment != experiment:
            raise ValueError("Completed trial points to different settings")
        for ref in (result.ledger, *result.evidence):
            _read_ref(ref)
        return result
    inference = designer_kwargs.get("inference_policy")
    coordinator = RTLOptCoordinator(
        campaign_id=settings.campaign_id,
        context=settings.design,
        policy=settings.policy,
        output_dir=root,
        testbench_top=settings.testbench_top,
        success_marker=settings.success_marker,
        liberty=settings.liberty.path if settings.liberty else None,
        max_iterations=settings.attempt_budget,
        novelty_guard=True,
        continue_after_inference_failure=inference.continue_after_failure if inference else False,
        inference_policy_sha256=inference.sha256 if inference else None,
        experiment_sha256=experiment.sha256,
    )
    reflector = (
        ReflectiveLearner(ReflectiveConfig(**settings.model["reflective_learner"]))
        if not research or research["arm"] == "C"
        else None
    )
    physical_results = {}
    physical_failures = {}
    experience_history = []
    measured_entries = []
    historical_experience = _load_historical_experience(settings)

    def build_experience():
        if contract is not None:
            contract.validate_current()
        return experience_bundle(
            experience_history,
            measured_entries,
            PHYSICAL_DIRECTIONS,
            parent_policy=settings.optimization_parent,
            max_chars=settings.experience_chars,
            historical_experience=historical_experience,
            behavioral_contract=contract,
        )

    def record_measurement(candidate, outcome):
        physical_item = physical_results.get(candidate)
        report = None
        if physical_item:
            report_path = _read_ref(
                ArtifactRef(
                    path=physical_item["result_path"], sha256=physical_item["result_sha256"]
                )
            )
            report = validate(
                json.loads(report_path.read_text()),
                {
                    "candidate_rtl_sha256": outcome.proposal.candidate_sha256,
                    "golden_rtl_sha256": optimization_target(settings.design).sha256,
                    "design_manifest_sha256": settings.design.manifest.sha256,
                    "design_id": settings.design.design_id,
                },
            )
            measured_entries.append({"candidate_id": candidate, "report": report})
        return report

    async def reflect(outcome, feedback, physical):
        if reflector is None:
            raise ValueError("LLM reflection forbidden in this control")
        candidate = outcome.proposal.candidate_id
        if outcome.evaluation is None:
            phase = "unscored"
            transformed = await asyncio.to_thread(
                reflector.refine_unscored,
                proposal=outcome.proposal,
                disposition=outcome.disposition,
                reason=outcome.reason,
                deterministic_feedback=feedback,
                output_dir=root,
                campaign_id=settings.campaign_id,
                prior_experience=build_experience(),
            )
        else:
            phase = "physical" if physical else "local"
            eid = outcome.evaluation.evaluation_id
            result = physical_results.get(candidate) if physical else None
            failure = physical_failures.get(candidate) if physical else None
            if physical and result is None and failure is None:
                raise RuntimeError("Physical reflection lacks measurement or failure evidence")
            transformed = await asyncio.to_thread(
                reflector.refine,
                evaluation_path=root / candidate / "evaluations" / eid / "evaluation.json",
                deterministic_feedback=feedback,
                output_dir=root,
                campaign_id=settings.campaign_id,
                phase=phase,
                physical_result_path=result["result_path"] if result else None,
                physical_result_sha256=result["result_sha256"] if result else None,
                physical_failure=failure,
                prior_experience=build_experience(),
            )
        receipt = root / candidate / "reflections" / f"{settings.campaign_id}-{phase}.json"
        coordinator.record_reflection(candidate, receipt, transformed)
        report = record_measurement(candidate, outcome)
        experience_history.append(
            _experience_record(
                outcome,
                receipt,
                report,
                root,
                include_rtl=True,
                failure_log_chars=settings.model["reflective_learner"].get(
                    "failure_log_chars", 4096
                ),
            )
        )
        return transformed

    if (
        not physical_options
        or settings.feedback_mode != "auto"
        or settings.stop_policy != "fixed_budget"
    ):
        raise ValueError("Full campaigns require physical PPA, LLM feedback and a fixed budget")
    reason = "BUDGET_EXHAUSTED"
    adopt_candidate = None
    if adopt_run_id is not None:
        sessions = root.glob(f"*/physical_automation/{settings.campaign_id}-physical/session.json")
        pending = [
            path.parents[2].name
            for path in sessions
            if json.loads(path.read_bytes())["stage"] == "DISPATCH_INTENT"
        ]
        if len(pending) != 1:
            raise ValueError(
                "No unique interrupted physical dispatch matches --physical-adopt-run-id"
            )
        adopt_candidate = pending[0]

    async def physical(outcome: IterationOutcome) -> str:
        if (
            validate_design_contract(
                REPO_ROOT,
                manifest_path=settings.design.manifest.path,
                pins_file=physical_options["pins"],
            )
            != settings.physical["contract"]
        ):
            raise ValueError("Physical inputs changed after trial admission")
        candidate_id = outcome.proposal.candidate_id
        job = PhysicalAutomation(
            PhysicalAutomationConfig(
                **physical_options,
                proposal=root / candidate_id / "proposal.json",
                manifest=Path(settings.design.manifest.path),
                baseline_report=Path(settings.design.baseline_report.path),
                output_dir=root,
                campaign_id=settings.campaign_id + "-physical",
                testbench_top=settings.testbench_top,
                success_marker=settings.success_marker,
                liberty=Path(settings.liberty.path) if settings.liberty else None,
            )
        )
        try:
            result = await asyncio.to_thread(
                job.run, adopt_run_id=adopt_run_id if candidate_id == adopt_candidate else None
            )
        except PhysicalRunFailed as exc:
            physical_failures[candidate_id] = {
                "status": "UNAVAILABLE",
                "conclusion": exc.run.get("conclusion"),
                "url": exc.run.get("url"),
            }
            feedback = (
                "PHYSICAL_RUN_FAILED: No valid routed PPA evidence; do not claim a gain. "
                + outcome.learning.feedback_for_designer
            )[:2048]
        else:
            physical_results[candidate_id] = result
            selection = result["physical_selection"]
            feedback = (
                "WORKER-VALIDATED ROUTED PPA (not independent replay): "
                + selection["status"]
                + "; "
                + "; ".join(f"{k}: {v}" for k, v in selection["metric_verdicts"].items())
                + ". "
                + outcome.learning.feedback_for_designer
            )[:2048]
        return feedback

    if research:
        from agents.ablation_control import run_control, write_new

        if adopt_run_id is not None or historical_experience or coordinator.events:
            raise ValueError(
                "Ablation requires a fresh isolated trial with no historical experience"
            )

        def observe(outcome, include_history, *, already_reflected):
            candidate = outcome.proposal.candidate_id
            if not already_reflected:
                report = record_measurement(candidate, outcome)
                if include_history:
                    experience_history.append(
                        _experience_observation(
                            outcome,
                            {"physical_failure": physical_failures.get(candidate)},
                            report,
                            root,
                            include_rtl=True,
                            failure_log_chars=settings.model["reflective_learner"].get(
                                "failure_log_chars", 4096
                            ),
                        )
                    )
            measured = physical_results.get(candidate)
            failure = physical_failures.get(candidate)
            if measured:
                return {
                    "status": "MEASURED",
                    "result_path": measured["result_path"],
                    "result_sha256": measured["result_sha256"],
                }
            if failure:
                return failure
            return {"status": "NOT_ADMITTED"}

        with ThreadPoolExecutor() as executor:
            async with await Manager.from_exchange_factory(
                factory=LocalExchangeFactory(), executors=executor
            ) as manager:

                async def launch_designer(seed):
                    return await manager.launch(DesignerAgent(**{**designer_kwargs, "seed": seed}))

                trace = await run_control(
                    arm=research["arm"],
                    seed=settings.model["seed"],
                    sampling_mode=research["sampling_mode"],
                    coordinator=coordinator,
                    launch_designer=launch_designer,
                    evaluator=await manager.launch(EvaluatorAgent()),
                    learner=await manager.launch(LearnerAgent()),
                    build_context=build_experience,
                    verified=_verified,
                    physical=physical,
                    reflect=reflect,
                    observe=observe,
                    unscored=unscored_attempt_feedback,
                )
        trace["experiment_sha256"] = experiment.sha256
        write_new(root / "ablation_trace.json", trace)
        reflected = sum(bool(row.get("llm_reflected")) for row in trace["rows"])
        complete = (
            len(trace["rows"]) == settings.attempt_budget
            and trace["rows"][-1]["disposition"] != "INFERENCE_FAILED"
        )
        reason = "BUDGET_EXHAUSTED" if complete else "INFERENCE_FAILED"
        events = []  # No historical ledger adoption in research controls.
    else:
        feedback = None
        stopped = False
        coordinator.record_interrupted_attempt()
        events = list(coordinator.events)
        for index, event in enumerate(events):
            if event["event"] == "STARTED":
                expected = sha256_text(feedback) if feedback is not None else None
                if event.get("learner_feedback_sha256") != expected:
                    raise ValueError("Recovered Designer feedback chain differs from LLM receipt")
                if event.get("optimization_context_sha256") != sha256_text(build_experience()):
                    raise ValueError("Recovered Designer optimization context differs from ledger")
            elif event["event"] == "COMPLETED":
                recorded = any(
                    item["event"] == "REFLECTED"
                    and item.get("candidate_id") == event["candidate_id"]
                    for item in events
                )
                if not recorded and any(item["event"] == "STARTED" for item in events[index + 1 :]):
                    raise ValueError(
                        "Historical Designer attempt lacks required preceding reflection"
                    )
                outcome = coordinator.read_outcome(event)
                if outcome.learning:
                    feedback = outcome.learning.feedback_for_designer
                elif outcome.disposition in {"SKIPPED", "REPEATED"}:
                    if outcome.proposal is None:
                        raise ValueError("Unscored attempt lacks its persisted proposal")
                    # read_outcome verified artifact hashes; reconstruct deterministic advice.
                    feedback = unscored_attempt_feedback(
                        outcome.proposal, outcome.disposition, outcome.reason
                    )
                routed = _verified(outcome)
                if routed:
                    feedback = await physical(outcome)
                if not feedback:
                    raise ValueError("Recovered completed attempt lacks evaluation evidence")
                feedback = await reflect(outcome, feedback, routed)
            elif (
                event["event"] == "INFERENCE_FAILED"
                and not coordinator.continue_after_inference_failure
            ):
                reason = "INFERENCE_FAILED"
                stopped = True
            elif event["event"] == "DECISION":
                stopped = True
                reason = event["reason"]
        if not stopped and coordinator.attempts_started < settings.attempt_budget:
            with ThreadPoolExecutor() as executor:
                async with await Manager.from_exchange_factory(
                    factory=LocalExchangeFactory(), executors=executor
                ) as manager:
                    outcomes = await coordinator.run_campaign(
                        designer=await manager.launch(DesignerAgent(**designer_kwargs)),
                        evaluator=await manager.launch(EvaluatorAgent()),
                        learner=await manager.launch(LearnerAgent()),
                        initial_feedback=feedback,
                        feedback_mode=settings.feedback_mode,
                        resume=bool(events),
                        post_evaluation=physical,
                        fixed_budget=True,
                        feedback_transform=reflect,
                        experience_factory=build_experience,
                    )
            if (
                outcomes
                and outcomes[-1].disposition == "INFERENCE_FAILED"
                and (
                    not coordinator.continue_after_inference_failure
                    or not any(event["event"] == "COMPLETED" for event in coordinator.events)
                )
            ):
                reason = "INFERENCE_FAILED"
        # Validate the full feedback chain independently of the live callback.
        expected_feedback = None
        pending = None
        completed = 0
        reflected = 0
        for event in coordinator.events:
            if event["event"] == "STARTED":
                if pending is not None or event.get("learner_feedback_sha256") != expected_feedback:
                    raise ValueError("Designer started without required LLM feedback")
            elif event["event"] == "COMPLETED":
                if pending is not None:
                    raise ValueError("Completed attempt lacks preceding LLM reflection")
                pending = event["candidate_id"]
                completed += 1
            elif event["event"] == "REFLECTED":
                if pending != event.get("candidate_id"):
                    raise ValueError("Reflection does not follow its completed attempt")
                expected_feedback = event["feedback_sha256"]
                pending = None
                reflected += 1
        if pending is not None:
            raise ValueError("Final attempt lacks required LLM reflection")
        complete = reflected == completed == coordinator.attempts_started == settings.attempt_budget
    # Promotion is not the measured objective. Preserve the independent replay
    # policy but report worker-validated gains and exploration candidates.
    selected = ()  # independent promotion IDs, intentionally separate
    objective = "ROUTED_PARETO"
    measured_summary = summarize_measurements(measured_entries, PHYSICAL_DIRECTIONS)
    lines = [
        "# Campaign PPA report",
        "",
        f"Campaign status: {'COMPLETE' if complete else 'INCOMPLETE'}",
        (
            f"Research ablation arm {research['arm']}; accepted LLM reflections: {reflected}"
            if research
            else f"Accepted LLM reflections: {reflected}/{settings.attempt_budget}"
        ),
        f"Physically measured candidates: {len(physical_results)}",
        f"Measured optimization verdict: {measured_summary['verdict']}",
        f"Measured strict improvements: {measured_summary['improved_ids']}",
        f"Exploration frontier: {measured_summary['frontier_ids']}",
        f"Equal metric vectors (not proof of equal netlists): {measured_summary['equal_metric_vectors']}",
        "Worker-validated results only; no independent promotion.",
        "",
    ]
    for candidate, item in physical_results.items():
        lines.extend(
            [
                f"## Candidate {candidate}",
                f"Optimization verdict: {item['physical_selection']['status']}",
                markdown(json.loads(Path(item["result_path"]).read_text())),
                "",
            ]
        )
    for candidate, failure in physical_failures.items():
        lines.extend([f"## Candidate {candidate}", f"PPA unavailable: {failure}", ""])
    if not physical_results and not physical_failures:
        lines.append("No candidate met all physical admission gates.")
    report_path = root / "ppa_report.md"
    report_text = "\n".join(lines) + "\n"
    if report_path.is_symlink():
        raise ValueError("Campaign report symlink refused")
    if report_path.exists():
        if report_path.read_text(encoding="utf-8") != report_text:
            raise ValueError("Existing report differs from recovered evidence")
    else:
        with report_path.open("x", encoding="utf-8") as stream:
            stream.write(report_text)
    if events and events[-1]["event"] == "DECISION":
        if tuple(events[-1]["candidates"]) != selected:
            raise ValueError("Recovered decision differs from persisted evidence")
    else:
        coordinator.record_decision(reason=reason, candidates=selected)
    ledger = artifact_ref(root / f"{settings.campaign_id}.jsonl")
    result = ExperimentResult(
        campaign_id=settings.campaign_id,
        completed_at_utc=datetime.now(timezone.utc),
        experiment=experiment,
        ledger=ledger,
        attempts_started=coordinator.attempts_started,
        stop_reason=reason,
        objective=objective,
        selected_candidate_ids=selected,
        schema_version="rtlrecipe.result.v2",
        status=measured_summary["verdict"],
        campaign_status="COMPLETE" if complete else "INCOMPLETE",
        measured_candidate_count=len(measured_entries),
        measured_improvement_candidate_ids=tuple(measured_summary["improved_ids"]),
        exploration_candidate_ids=tuple(measured_summary["frontier_ids"]),
        measured_summary=measured_summary,
        evidence=tuple(
            artifact_ref(path)
            for path in sorted(root.rglob("*"))
            if path.is_file()
            and not path.is_symlink()
            and not path.name.endswith(".lock")
            and path not in {Path(experiment.path), Path(ledger.path)}
        ),
    )
    _write_json(result_path, result.model_dump(mode="json"))
    return result


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare", help="Measure a baseline with local open-source tools")
    run = sub.add_parser("run", help="Validate or execute one or more isolated Academy trials")
    for command in (prepare, run):
        command.add_argument("--manifest", type=Path, required=True)
        command.add_argument("--output-dir", type=Path, required=True)
        command.add_argument("--testbench-top", required=True)
        command.add_argument("--success-marker", required=True)
        command.add_argument("--liberty", type=Path)
        command.add_argument("--toolchain-config", type=Path)
    reference = run.add_mutually_exclusive_group(required=True)
    reference.add_argument("--baseline-report", type=Path)
    reference.add_argument(
        "--auto-baseline",
        action="store_true",
        help="Prepare or reuse a fresh hash-bound local reference before the Academy trial",
    )
    run.add_argument("--campaign-id", default="trial")
    run.add_argument("--max-iterations", type=int, default=2)
    run.add_argument(
        "--optimization-parent",
        choices=("golden", "pareto"),
        default="pareto",
        help="Golden regeneration control, or refine a measured nondominated correct parent",
    )
    run.add_argument("--experience-chars", type=int, default=65536)
    run.add_argument(
        "--experience-from",
        action="append",
        type=Path,
        default=[],
        help="Explicit same-design completed prior result.json; advisory only",
    )
    run.add_argument("--no-gain-patience", type=int, default=2)
    run.add_argument(
        "--stop-policy",
        choices=("fixed_budget", "adaptive_budget"),
        default="fixed_budget",
        help="Consume all reserved attempts, or permit early no-gain/repeat stopping",
    )
    run.add_argument(
        "--feedback-mode",
        choices=("auto", "none"),
        default="auto",
        help="Use normal iterative feedback or hide it from all Designer attempts",
    )
    run.add_argument("--seeds", nargs="+", type=int)
    run.add_argument(
        "--execute", action="store_true", help="Authorize configured model calls and EDA"
    )
    run.add_argument(
        "--allow-remote-model",
        action="store_true",
        help="Authorize transferring design inputs to the configured remote endpoint",
    )
    run.add_argument("--physical-pins", type=Path)
    run.add_argument("--physical-github-repo")
    run.add_argument("--physical-branch")
    run.add_argument(
        "--physical-allow-git-push",
        action="store_true",
        help="Authorize candidate publication and hosted paired PPA",
    )
    run.add_argument("--physical-create-branch", action="store_true")
    run.add_argument("--physical-adopt-run-id", type=int)
    run.add_argument("--research-ablation-arm", choices=("A", "B", "C"))
    run.add_argument("--research-study", type=Path)
    arguments = sys.argv[1:]
    if arguments and arguments[0].startswith("--") and arguments[0] != "--help":
        arguments = ["run", *arguments]
    return parser.parse_args(arguments)


async def main() -> int:
    args = _arguments()
    research = None
    if args.command == "run" and (args.research_ablation_arm or args.research_study):
        from scripts.benchmark.ablation import admit_args

        research = admit_args(args)
    if args.command == "run" and args.physical_pins is None:
        raise ValueError(
            "Full campaigns require --physical-pins; use prepare for baseline-only checks"
        )
    if (
        args.command == "run"
        and args.feedback_mode == "none"
        and args.stop_policy != "fixed_budget"
    ):
        raise ValueError("Feedback-disabled controls require a fixed attempt budget")
    manifest = args.manifest.resolve(strict=True)
    _validate_design(manifest)
    selected_design = load_design(manifest)
    validate_pilot(
        manifest,
        testbench_top=args.testbench_top,
        success_marker=args.success_marker,
        pins=args.physical_pins.resolve(strict=True)
        if args.command == "run" and args.physical_pins is not None
        else None,
    )
    if (
        args.command == "run"
        and selected_design.bundle is not None
        and len(selected_design.bundle.clock_ports) > 1
    ):
        raise ValueError(
            "F09 qualification-only multi-clock profile: autonomous campaigns remain blocked"
        )
    output = _disjoint_output(args.output_dir, manifest)
    snapshot = run_preflight(args.toolchain_config) if args.toolchain_config else None
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", args.testbench_top) or not args.success_marker:
        raise ValueError("A valid testbench top and a nonempty success marker are required")
    if args.command == "prepare":
        before = load_design(manifest)
        paths = [
            manifest,
            *before.rtl_files,
            *before.testbenches,
            before.specification,
            *(path for path, _ in before.testbench_dependencies),
        ]
        paths.extend(path for path in (before.constraints, before.workload, args.liberty) if path)
        if before.bundle is not None:
            paths.extend(before.bundle.base / name for name, _ in before.bundle.pins)
        refs = [artifact_ref(path) for path in paths]
        output.mkdir(parents=True, exist_ok=False)
        report, path = run_baseline(
            manifest,
            testbench_top=args.testbench_top,
            success_marker=args.success_marker,
            output_dir=output,
            liberty=args.liberty,
        )
        for ref in refs:
            _read_ref(ref)
        if snapshot:
            save_snapshot(snapshot, output / "toolchain.json")
        print(path)
        return 0 if report["overall_status"].endswith("PHYSICAL_PPA_PENDING") else 1

    kwargs = load_designer_kwargs()
    endpoint = kwargs.get("base_url")
    if args.execute and (
        not endpoint
        or (
            urlsplit(endpoint).hostname not in {"localhost", "127.0.0.1", "::1"}
            and not args.allow_remote_model
        )
    ):
        raise ValueError(
            "Use a configured OpenAI-compatible endpoint and authorize remote inference explicitly"
        )
    learner = load_learner_kwargs(kwargs)
    if args.feedback_mode != "auto" or args.stop_policy != "fixed_budget":
        raise ValueError("Required LLM learning uses auto feedback and a fixed attempt budget")
    if args.execute and (
        not os.environ.get(learner["key_env"])
        or not os.environ.get(kwargs.get("api_key_env", "RTLOPT_LLM_API_KEY"))
    ):
        raise ValueError("Both LLM API credentials must be configured")
    if args.execute and (
        urlsplit(learner["base_url"]).hostname not in {"localhost", "127.0.0.1", "::1"}
        and not args.allow_remote_model
    ):
        raise ValueError("Explicit authorization required for remote Learner inference")

    ReflectiveConfig(
        **learner,
        seed=int(
            os.environ.get(
                "RTLOPT_LEARNER_SEED", str(args.seeds[0] if args.seeds else kwargs["seed"])
            )
        ),
    )

    if args.auto_baseline:
        if not args.execute or snapshot is None or args.toolchain_config is None:
            raise ValueError("--auto-baseline requires --execute and a pinned --toolchain-config")

        def reference_identity() -> dict:
            design = load_design(manifest)
            inputs = [
                manifest,
                *design.rtl_files,
                *design.testbenches,
                design.specification,
                *(path for path, _ in design.testbench_dependencies),
            ]
            if design.bundle is not None:
                inputs.extend(design.bundle.base / name for name, _ in design.bundle.pins)
            inputs.extend(
                path
                for path in (
                    design.constraints,
                    design.workload,
                    args.liberty,
                    args.toolchain_config,
                )
                if path is not None
            )
            return {
                "inputs": [artifact_ref(path).model_dump(mode="json") for path in inputs],
                "runtime_source": _source_identity(),
                "toolchain": snapshot,
                "testbench_top": args.testbench_top,
                "success_marker": args.success_marker,
            }

        def measure_reference(directory: Path) -> Path:
            _, report_path = run_baseline(
                manifest,
                testbench_top=args.testbench_top,
                success_marker=args.success_marker,
                output_dir=directory,
                liberty=args.liberty,
            )
            save_snapshot(snapshot, directory / "toolchain.json")
            return Path(report_path)

        def validate_reference(report_path: Path) -> None:
            reference_context = load_design_context(manifest, report_path)
            measured = _admit_baseline(
                reference_context,
                testbench_top=args.testbench_top,
                success_marker=args.success_marker,
            )
            library = optional_artifact_ref(args.liberty)
            if library is not None and (
                measured.technology_mapping.get("status") != "PASS"
                or measured.technology_mapping.get("liberty", {}).get("sha256") != library.sha256
            ):
                raise ValueError("Auto-baseline mapping does not match the requested Liberty")

        args.baseline_report = prepare_reference(
            output,
            identity=reference_identity,
            measure=measure_reference,
            validate=validate_reference,
        )

    context = load_design_context(manifest, args.baseline_report)
    baseline = _admit_baseline(
        context, testbench_top=args.testbench_top, success_marker=args.success_marker
    )
    liberty = optional_artifact_ref(args.liberty)
    if liberty is not None and (
        baseline.technology_mapping.get("status") != "PASS"
        or baseline.technology_mapping.get("liberty", {}).get("sha256") != liberty.sha256
    ):
        raise ValueError("Mapped selection needs a baseline measured with the same Liberty file")
    physical = None
    if args.physical_pins is not None:
        if not (
            args.physical_github_repo and args.physical_branch and args.physical_allow_git_push
        ):
            raise ValueError(
                "Physical evaluation requires a repository, dedicated branch and publication authorization"
            )
        physical = dict(
            repo_root=REPO_ROOT,
            pins=args.physical_pins.resolve(strict=True),
            github_repo=args.physical_github_repo,
            branch=args.physical_branch,
            allow_push=True,
            create_branch=args.physical_create_branch,
        )
        if context.source_kind != "open_source" or not output.is_relative_to(REPO_ROOT):
            raise ValueError(
                "Hosted physical publication requires public RTL and repository-contained output"
            )
    elif any(
        (
            args.physical_github_repo,
            args.physical_branch,
            args.physical_allow_git_push,
            args.physical_create_branch,
            args.physical_adopt_run_id,
        )
    ):
        raise ValueError("Physical options require --physical-pins")
    seeds = args.seeds if args.seeds is not None else [kwargs["seed"]]
    if (
        not 1 <= len(seeds) <= 100
        or len(set(seeds)) != len(seeds)
        or (len(seeds) > 1 and not kwargs.get("send_seed", True))
        or any(not 0 <= seed < 2**32 for seed in seeds)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,90}", args.campaign_id)
        or (args.physical_adopt_run_id is not None and len(seeds) != 1)
    ):
        raise ValueError("Specify a safe campaign ID and 1–100 distinct 32-bit seeds")
    stages = EvaluationPolicy().enabled_stages
    if liberty:
        stages += ("technology_mapping",)
    policy = EvaluationPolicy(
        enabled_stages=stages,
        required_gates=EvaluationPolicy().required_gates + ("generic_synthesis",),
        synthesize_after_unproved=True,
    )
    source = _source_identity()
    model = {key: asdict(val) if key == "inference_policy" else val for key, val in kwargs.items()}
    if "inference_policy" in model:
        model["inference_policy"]["schedules"] = {
            name: list(budgets) for name, budgets in model["inference_policy"]["schedules"].items()
        }
    if snapshot is None:
        snapshot = {
            "tools": {
                name: {
                    "path": executable,
                    "version": get_tool_version([executable, *flags], cwd=REPO_ROOT),
                }
                if (executable := shutil.which(name))
                else None
                for name, flags in TOOLS.items()
            }
        }
    physical_record = None
    if physical:
        physical_record = {
            "contract": validate_design_contract(
                REPO_ROOT, manifest_path=manifest, pins_file=physical["pins"]
            ),
            "repository": physical["github_repo"],
            "branch": physical["branch"],
            "create_branch": physical["create_branch"],
        }
    inference_failed = False
    for seed in seeds:
        campaign_id = f"{args.campaign_id}-{seed}"
        settings = ExperimentSettings(
            campaign_id=campaign_id,
            runtime_revision=git_commit() or "source-snapshot",
            source_files=source,
            design=context,
            policy=policy,
            testbench_top=args.testbench_top,
            success_marker=args.success_marker,
            liberty=liberty,
            model={
                **model,
                "seed": seed,
                **({"research_ablation": research} if research else {}),
                "reflective_learner": asdict(
                    ReflectiveConfig(
                        **learner, seed=int(os.environ.get("RTLOPT_LEARNER_SEED", str(seed)))
                    )
                ),
            },
            toolchain=snapshot,
            physical=physical_record,
            attempt_budget=args.max_iterations,
            no_gain_patience=args.no_gain_patience,
            stop_policy=args.stop_policy,
            feedback_mode=args.feedback_mode,
            optimization_parent=args.optimization_parent,
            experience_chars=args.experience_chars,
            experience_sources=tuple(artifact_ref(path) for path in args.experience_from),
            behavioral_contract=reference_contract(context),
        )
        if research:
            from scripts.benchmark.ablation import validate_settings

            validate_settings(settings, args.research_study)
        if args.execute:
            result = await _trial(
                settings,
                output / campaign_id,
                {**kwargs, "seed": seed},
                physical,
                args.physical_adopt_run_id,
            )
            inference_failed |= result.stop_reason == "INFERENCE_FAILED"
            print(
                json.dumps(
                    {
                        "campaign_id": campaign_id,
                        "status": result.status,
                        "stop_reason": result.stop_reason,
                        "selected_candidate_ids": result.selected_candidate_ids,
                        "campaign_status": result.campaign_status,
                        "measured_improvement_candidate_ids": result.measured_improvement_candidate_ids,
                        "exploration_candidate_ids": result.exploration_candidate_ids,
                        "result": str(
                            output
                            / campaign_id
                            / ("ablation_result.json" if research else "result.json")
                        ),
                    }
                )
            )
        else:
            print(settings.model_dump_json())
    return int(inference_failed)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
