"""Independent audit of research trace; reconstruct visibility without running inference."""

from __future__ import annotations

import json
from pathlib import Path

from agents.ablation_control import check_trace, digest, sends_seed


def validate_temperature_events(events, model):
    """Validate new frozen temperature policy; historical F16 receipts lack the flag."""
    if "send_temperature" not in model:
        return
    send = model["send_temperature"]
    if type(send) is not bool:
        raise ValueError("Invalid frozen temperature policy")
    requested = model["temperature"] if send else None
    if any(
        event.get("temperature_parameter_sent") is not send
        or "temperature_requested" not in event
        or event["temperature_requested"] != requested
        for event in events
    ):
        raise ValueError("Inference receipt differs from frozen temperature policy")


def audit_chain(root, result, exp, events, inventory, study_path):
    from agents.context import optimization_target
    from agents.coordinator import RTLOptCoordinator
    from agents.correctness_guidance import reference_contract
    from agents.learning_engine import unscored_attempt_feedback
    from agents.optimization_experience import experience_bundle
    from agents.physical_selection import classify_worker_result
    from agents.reflective_learner import ReflectiveLearner, reflection_inference_events
    from agents.run_campaign import _experience_observation, _verified
    from rtlbaseline.backends.physical_profiles import PHYSICAL_DIRECTIONS
    from scripts.benchmark.ablation import validate_settings
    from scripts.benchmark.grade import checked, validate_worker

    job = validate_settings(exp, study_path)
    arm, seed = job["arm"], job["seed"]
    sampling_mode = exp.model["research_ablation"]["sampling_mode"]
    send_seed = sends_seed(sampling_mode)
    if exp.behavioral_contract != reference_contract(exp.design):
        raise ValueError("Behavioral contract drift")
    exp.behavioral_contract.validate_current()

    def evidence(path, expected=None):
        refs = [key for key, paths in inventory.items() if path in paths]
        if len(refs) != 1 or (expected is not None and refs[0] != expected):
            raise ValueError(f"No matching inventory evidence: {path.name}")
        return json.loads(checked({"path": str(path), "sha256": refs[0]}, root=root))

    trace = evidence(root / "ablation_trace.json")
    if trace["experiment_sha256"] != result.experiment.sha256:
        raise ValueError("Control trace not bound to experiment")
    history = []
    measured = []

    def context():
        return experience_bundle(
            history,
            measured,
            PHYSICAL_DIRECTIONS,
            parent_policy=exp.optimization_parent,
            max_chars=exp.experience_chars,
            behavioral_contract=exp.behavioral_contract,
        )

    initial = context()
    complete = check_trace(
        trace,
        events,
        arm=arm,
        seed=seed,
        initial_context_sha256=digest(initial),
        sampling_mode=sampling_mode,
    )
    if (
        result.campaign_status != ("COMPLETE" if complete else "INCOMPLETE")
        or len(trace["rows"]) != result.attempts_started
        or result.stop_reason != ("BUDGET_EXHAUSTED" if complete else "INFERENCE_FAILED")
    ):
        raise ValueError("Result completion differs from control trace")
    done = {e["candidate_id"]: e for e in events if e["event"] == "COMPLETED"}
    reflected = {e["candidate_id"]: e for e in events if e["event"] == "REFLECTED"}
    failed = {e["attempt_id"]: e for e in events if e["event"] == "INFERENCE_FAILED"}
    reflection_paths = [
        p for paths in inventory.values() for p in paths if p.parent.name == "reflections"
    ]
    if len(reflection_paths) != len(reflected):
        raise ValueError("Unbound or forbidden LLM reflection receipt")
    refs = {}
    profiling = {"designer": [], "learner": []}
    for row in trace["rows"]:
        cid = row["candidate_id"]
        attempt = root / cid
        visible = initial if arm == "A" else context()
        if digest(visible) != row["context_in_sha256"]:
            raise ValueError("Recomputed experience state differs from exposed context")
        context_path = attempt / "optimization_context.json"
        # Inference failure still consumes a reserved slot; no grade invented.
        if cid in failed:
            failure = evidence(attempt / "inference_failure.json", failed[cid]["evidence_sha256"])
            if (
                failure["candidate_id"] != cid
                or failure["error_code"] != failed[cid]["error_code"]
                or failure["stage"] != failed[cid]["stage"]
                or any(e.get("seed_parameter_sent") is not send_seed for e in failure["events"])
            ):
                raise ValueError("Inference failure receipt mismatch")
            validate_temperature_events(failure["events"], exp.model)
            profiling["designer"].extend(failure["events"])
            continue
        event = done[cid]
        for ref in event["artifacts"].values():
            checked(ref, root=attempt)
        observed = RTLOptCoordinator.read_outcome(event)
        proposal = observed.proposal
        if (
            proposal.candidate_id != cid
            or proposal.candidate_sha256 != event["candidate_sha256"]
            or proposal.learning_feedback_sha256 != row["feedback_in_sha256"]
            or proposal.optimization_context_sha256 != digest(visible)
            or proposal.spec_sha256 != exp.design.specification.sha256
            or proposal.baseline_report_sha256 != exp.design.baseline_report.sha256
            or checked(event["artifacts"]["optimization_context.json"], root=attempt)
            != visible.encode("utf-8")
            or event["artifacts"]["optimization_context.json"]["path"] != str(context_path)
        ):
            raise ValueError("Proposal feedback, source or context binding mismatch")
        metadata = json.loads(checked(event["artifacts"]["run_metadata.json"], root=attempt))
        inference = json.loads(checked(event["artifacts"]["inference_calls.json"], root=attempt))
        if (
            metadata["candidate_id"] != cid
            or metadata["seed"] != row["designer_seed_label"]
            or metadata["git_commit"] != exp.runtime_revision
            or metadata["model"] != exp.model["model"]
            or metadata["inference_calls_sha256"]
            != event["artifacts"]["inference_calls.json"]["sha256"]
            or inference["candidate_id"] != cid
            or inference["candidate_sha256"] != proposal.candidate_sha256
            or not inference["events"]
            or any(e.get("seed_parameter_sent") is not send_seed for e in inference["events"])
        ):
            raise ValueError("Designer seed, runtime or inference evidence mismatch")
        validate_temperature_events(inference["events"], exp.model)
        profiling["designer"].extend(inference["events"])
        eligible = _verified(observed)
        physical = row["physical"]
        if row["physical_eligible"] != eligible:
            raise ValueError("Physical gate differs from production predicate")
        report = None
        failure = None
        worker_sha = None
        if eligible:
            session = evidence(
                attempt / "physical_automation" / (exp.campaign_id + "-physical") / "session.json"
            )
            if physical["status"] == "MEASURED":
                report_path = Path(physical["result_path"])
                if not report_path.is_relative_to(attempt):
                    raise ValueError("Worker result escapes attempt")
                worker_sha = physical["result_sha256"]
                report = evidence(report_path, worker_sha)
                contract = exp.physical["contract"]
                validate_worker(
                    report,
                    {
                        "candidate_rtl_sha256": proposal.candidate_sha256,
                        "golden_rtl_sha256": optimization_target(exp.design).sha256,
                        "design_manifest_sha256": exp.design.manifest.sha256,
                        "design_id": exp.design.design_id,
                        "pins_sha256": contract["pins_sha256"],
                        "testbench_top": exp.testbench_top,
                        "success_marker": exp.success_marker,
                        "physical_profile": contract["physical_profile"],
                    },
                )
                if (
                    session["stage"] != "RESULTS_COLLECTED"
                    or session["result_sha256"] != worker_sha
                ):
                    raise ValueError("Worker result not bound to physical session")
                selection = classify_worker_result(report)
                deterministic = (
                    "WORKER-VALIDATED ROUTED PPA (not independent replay): "
                    + selection["status"]
                    + "; "
                    + "; ".join(f"{k}: {v}" for k, v in selection["metric_verdicts"].items())
                    + ". "
                    + observed.learning.feedback_for_designer
                )[:2048]
            elif physical["status"] == "UNAVAILABLE":
                terminal = session["terminal_run"]
                if terminal["conclusion"] == "success" or physical != {
                    "status": "UNAVAILABLE",
                    "conclusion": terminal["conclusion"],
                    "url": terminal["url"],
                }:
                    raise ValueError("Physical failure lacks matching terminal receipt")
                failure = physical
                deterministic = (
                    "PHYSICAL_RUN_FAILED: No valid routed PPA evidence; do not claim a gain. "
                    + observed.learning.feedback_for_designer
                )[:2048]
            else:
                raise ValueError("Eligible attempt lacks physical scoring")
        else:
            if physical != {"status": "NOT_ADMITTED"} or any(
                p.is_relative_to(attempt / "physical_automation")
                for paths in inventory.values()
                for p in paths
            ):
                raise ValueError("Physical evidence on unqualified candidate")
            deterministic = (
                observed.learning.feedback_for_designer
                if observed.learning
                else unscored_attempt_feedback(proposal, observed.disposition, observed.reason)
            )
        if row["deterministic_feedback"] != deterministic:
            raise ValueError("Deterministic feedback does not reproduce from evidence")

        # Provide only physical and evaluation bindings for deterministic controls;
        # never synthesize a reflection receipt or inference event for A/B.
        binding = {
            "candidate_sha256": proposal.candidate_sha256,
            "evaluation_sha256": event["artifacts"].get("evaluation", {}).get("sha256"),
            "physical_result_sha256": worker_sha,
            "physical_admission_status": physical["status"],
        }
        observation = {"physical_failure": failure}
        if arm == "C":
            receipt_ref = reflected[cid]["reflection"]
            receipt = evidence(Path(receipt_ref["path"]), receipt_ref["sha256"])
            if (
                receipt["status"] != "REFLECTION_ACCEPTED"
                or receipt["type"] != "REFLECTIVE_STRATEGY_ONLY"
                or receipt["feedback_sha256"] != digest(row["feedback_out"])
                or receipt["deterministic_feedback_sha256"] != digest(deterministic)
                or receipt["seed"] != seed
                or receipt["send_seed"] is not send_seed
                or receipt["model_requested"] != exp.model["reflective_learner"]["model"]
                or receipt.get("physical_result_sha256") != worker_sha
                or receipt.get("physical_failure") != failure
                or (
                    observed.evaluation is not None
                    and (
                        receipt.get("evaluation_sha256") != binding["evaluation_sha256"]
                        or receipt.get("candidate_sha256") != proposal.candidate_sha256
                    )
                )
                or (
                    observed.evaluation is None
                    and receipt.get("proposal_sha256") != event["artifacts"]["proposal"]["sha256"]
                )
                or not isinstance(receipt["inference"], dict)
                or receipt["inference"].get("seed_parameter_sent") is not send_seed
                or ReflectiveLearner._feedback_text(deterministic, receipt["strategy"])
                != row["feedback_out"]
            ):
                raise ValueError("Invalid or unbound reflective strategy receipt")
            calls = reflection_inference_events(receipt)
            model = exp.model["reflective_learner"]
            if "send_temperature" in model and (
                receipt.get("send_temperature") is not model["send_temperature"]
                or receipt.get("temperature") != model["temperature"]
            ):
                raise ValueError("Reflection receipt differs from frozen temperature policy")
            validate_temperature_events(calls, model)
            if not calls or any(e.get("seed_parameter_sent") is not send_seed for e in calls):
                raise ValueError("Reflection correction inference seed mismatch")
            if "inference_attempts" in receipt:
                model = exp.model["reflective_learner"]
                if any(
                    e.get("model_requested") != model["model"]
                    or e.get("model_returned") != model["model"]
                    or e.get("openrouter_provider_requested") != model["provider"]
                    or e.get("max_tokens_requested") != model["max_tokens"]
                    or e.get("user_prompt_sha256") != receipt["evidence_prompt_sha256"]
                    or e.get("finish_reason") != "stop"
                    or e.get("outcome") != "OK"
                    for e in calls
                ):
                    raise ValueError("Reflection correction changed frozen inference or evidence")
                if calls[0].get("system_prompt_sha256") != receipt["system_prompt_sha256"] or (
                    len(calls) == 2
                    and calls[1].get("system_prompt_sha256") == receipt["system_prompt_sha256"]
                ):
                    raise ValueError("Reflection correction instruction mismatch")
            observation = receipt
            binding["inference"] = receipt["inference"]
            if "inference_attempts" in receipt:
                binding["inference_attempts"] = receipt["inference_attempts"]
            profiling["learner"].extend(calls)
        refs[cid] = binding
        if report is not None:
            measured.append({"candidate_id": cid, "report": report})
        if arm != "A":
            history.append(
                _experience_observation(
                    observed,
                    observation,
                    report,
                    root,
                    include_rtl=True,
                    failure_log_chars=exp.model["reflective_learner"].get(
                        "failure_log_chars", 4096
                    ),
                )
            )
    return refs, profiling
