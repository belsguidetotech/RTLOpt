"""Hermetic executor audit; all operation doubles are SYNTHETIC_TEST only."""

import copy
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pytest
from test_benchmark_harness import _plan, _repo

import research.trial_executor as executor
import research.trial_runtime as runtime
from agents.candidate_handoff import build_evaluation_request
from agents.context import artifact_ref, load_design_context
from agents.coordinator import RTLOptCoordinator
from agents.inference.client import InferenceError
from agents.learning_engine import LearningEngine
from agents.schemas import (
    CandidateProposal,
    EvaluationPolicy,
    EvaluationResult,
    FormalResult,
    MetricComparison,
    MetricResult,
    PPAComparison,
    StageResult,
)
from research.recovery_experiment import _configuration

ORIGIN = "SYNTHETIC_TEST"


def task(*, arm="single_shot", trial="a" * 20, **changes):
    return {
        "trial_id": trial,
        "design_id": "counter_12",
        "arm": arm,
        "model": "SYNTHETIC_TEST/model",
        "seed_requested": 11,
        "split": "pilot",
        "max_attempts": 2,
        "max_model_calls": 4,
        "max_total_tokens": 20000,
        "max_physical_runs_for_scoring": 2,
        "max_eda_wall_seconds": 100,
        **changes,
    }


@pytest.fixture
def freeze_inputs(tmp_path, monkeypatch):
    repo = _repo(tmp_path / "repo")
    plan = _plan(repo)
    snapshot = {"commit": "a" * 40, "tree_sha256": "b" * 64, "files_sha256": {}}
    monkeypatch.setattr(executor, "source_snapshot", lambda _: copy.deepcopy(snapshot))
    return repo, plan, tmp_path / "results", snapshot


def test_freeze_resume_checks_schedule_inputs_plan_and_code(freeze_inputs):
    repo, plan, output, snapshot = freeze_inputs
    frozen = executor.freeze(repo, plan, output, resume=False)
    assert executor.freeze(repo, plan, output, resume=True) == frozen
    with pytest.raises(executor.ExecutionError, match="resume"):
        executor.freeze(repo, plan, output, resume=False)
    snapshot["tree_sha256"] = "c" * 64
    with pytest.raises(executor.ExecutionError, match="implementation"):
        executor.freeze(repo, plan, output, resume=True)
    snapshot["tree_sha256"] = "b" * 64
    plan.write_text(plan.read_text() + "\n# changed preregistration source\n")
    with pytest.raises(executor.ExecutionError, match="Plan"):
        executor.freeze(repo, plan, output, resume=True)


@pytest.mark.parametrize("target", ("schedule", "golden"))
def test_freeze_refuses_tampered_schedule_or_reference(freeze_inputs, target):
    repo, plan, output, _ = freeze_inputs
    executor.freeze(repo, plan, output, resume=False)
    if target == "schedule":
        path = output / "manifests/pilot_schedule.json"
        data = json.loads(path.read_text())
        data["tasks"][0]["model"] = "unregistered-model"
        path.write_text(json.dumps(data))
    else:
        (repo / "design/rtl.v").write_text("module top; wire changed; endmodule\n")
    with pytest.raises(executor.ExecutionError):
        executor.freeze(repo, plan, output, resume=True)


def test_source_snapshot_hashes_actual_source_and_lock(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        executor.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout="a" * 40 + "\n")
    )
    (tmp_path / "agents").mkdir()
    source = tmp_path / "agents/designer.py"
    source.write_text("# SYNTHETIC_TEST source\n")
    (tmp_path / "agents/config.yaml").write_text("kind: SYNTHETIC_TEST\n")
    (tmp_path / "pyproject.toml").write_text("# SYNTHETIC_TEST project\n")
    lock = tmp_path / "uv.lock"
    lock.write_text("SYNTHETIC_TEST lock\n")
    before = executor.source_snapshot(tmp_path)
    source.write_text("# changed SYNTHETIC_TEST source\n")
    after = executor.source_snapshot(tmp_path)
    assert before["tree_sha256"] != after["tree_sha256"]
    assert after["files_sha256"]["uv.lock"] == executor.digest(lock)
    assert after["commit"] == "a" * 40


def test_dry_run_never_dispatches_and_reports_missing_cost(freeze_inputs, monkeypatch):
    repo, plan, output, _ = freeze_inputs

    def prohibited(*args, **kwargs):
        raise AssertionError("Dry-run dispatched a model, EDA command or remote workflow")

    monkeypatch.setattr(runtime, "execute_trials", prohibited)
    monkeypatch.setattr(runtime.OpenAICompatibleChat, "generate", prohibited)
    monkeypatch.setattr(runtime.EvaluationEngine, "evaluate", prohibited)
    monkeypatch.setattr(runtime.PhysicalAutomation, "run", prohibited)
    monkeypatch.setattr(executor.subprocess, "run", prohibited)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "trial_executor",
            "--repo",
            str(repo),
            "--plan",
            str(plan),
            "--output-dir",
            str(output),
            "--dry-run",
        ],
    )
    assert executor.main() == 0
    trials = [json.loads(p.read_text()) for p in (output / "trials").glob("*.json")]
    assert len(trials) == 6
    assert all(t["status"] == "BLOCKED_NOT_EXECUTED" for t in trials)
    assert all(t["model_calls"] == t["physical_scoring_runs"] == 0 for t in trials)
    budget = json.loads((output / "manifests/budget.json").read_text())
    assert budget["estimated_inference_upper_cost_usd"] is None
    assert budget["total_measured_cost_usd"] is None
    assert budget["max_paired_physical_runs"] == 12


def test_stage_receipt_resume_is_idempotent(tmp_path):
    store = executor.TrialStore(tmp_path, task(), "b" * 64)
    calls = []
    evidence = tmp_path / "SYNTHETIC_TEST.json"

    def operation():
        calls.append("called")
        executor.write_new(evidence, {"kind": ORIGIN})
        return {"kind": ORIGIN, "status": "DONE"}, [evidence]

    first = store.stage("1:generate", operation)
    resumed = executor.TrialStore(tmp_path, task(), "b" * 64)
    assert resumed.stage("1:generate", operation) == first
    assert calls == ["called"]


def test_interrupted_stage_requires_authoritative_receipt_without_repeat(tmp_path):
    store = executor.TrialStore(tmp_path, task(), "b" * 64)
    calls = []

    def interrupted():
        calls.append("side_effect")
        raise RuntimeError("SYNTHETIC_TEST process crash after side effect")

    with pytest.raises(RuntimeError):
        store.stage("1:physical", interrupted)
    resumed = executor.TrialStore(tmp_path, task(), "b" * 64)
    with pytest.raises(executor.AmbiguousStage):
        resumed.stage("1:physical", interrupted)
    assert calls == ["side_effect"]
    evidence = tmp_path / "receipt.json"
    executor.write_new(evidence, {"kind": ORIGIN, "run_id": "101"})
    response = resumed.stage(
        "1:physical",
        interrupted,
        reconcile=lambda: ({"kind": ORIGIN, "run_id": "101"}, [evidence]),
    )
    assert response["run_id"] == "101"
    assert calls == ["side_effect"]


@pytest.mark.parametrize("corruption", ("missing", "tampered", "symlink", "ledger"))
def test_missing_or_tampered_evidence_stops_resume(tmp_path, corruption):
    store = executor.TrialStore(tmp_path, task(), "b" * 64)
    evidence = tmp_path / "evidence.json"
    executor.write_new(evidence, {"kind": ORIGIN})
    store.stage("1:evaluate", lambda: ({"kind": ORIGIN}, [evidence]))
    if corruption == "missing":
        evidence.unlink()
    elif corruption == "tampered":
        evidence.write_text("{}")
    elif corruption == "symlink":
        original = tmp_path / "original.json"
        evidence.rename(original)
        evidence.symlink_to(original)
    else:
        data = store.path.read_text().replace('"event": "DONE"', '"event": "UNTRUSTED"')
        store.path.write_text(data)
    with pytest.raises(executor.ExecutionError):
        resumed = executor.TrialStore(tmp_path, task(), "b" * 64)
        resumed.verify()


def test_reserved_unknown_model_usage_is_not_zero(tmp_path):
    store = executor.TrialStore(tmp_path, task(), "b" * 64)

    class FailingClient:
        def generate(self, **kwargs):
            raise InferenceError("SYNTHETIC_TEST model transport failure")

    chat = executor.MeteredChat(FailingClient(), store)
    with pytest.raises(InferenceError):
        chat.generate(system_prompt="SYNTHETIC_TEST", user_prompt="input", max_tokens=128)
    result = executor.usage(store)
    assert result["model_calls"] == 1
    assert result["allocated_tokens"] > 128
    assert result["total_tokens"] is None
    assert result["model_usage_audited"] is False
    assert result["budget_audited"] is False


def test_model_call_and_token_budgets_prevent_dispatch(tmp_path):
    class Client:
        calls = 0

        def generate(self, **kwargs):
            self.calls += 1
            return "SYNTHETIC_TEST", "stop", {"usage": {"prompt_tokens": 2, "completion_tokens": 3}}

    store = executor.TrialStore(tmp_path / "calls", task(max_model_calls=1), "b" * 64)
    client = Client()
    chat = executor.MeteredChat(client, store)
    chat.generate(system_prompt="test", user_prompt="test", max_tokens=128)
    with pytest.raises(InferenceError, match="budget"):
        chat.generate(system_prompt="test", user_prompt="test", max_tokens=128)
    assert client.calls == 1
    limited = executor.TrialStore(tmp_path / "tokens", task(max_total_tokens=10), "b" * 64)
    with pytest.raises(executor.ExecutionError, match="budget"):
        limited.reserve_call(prompt_bytes=1, max_tokens=1)
    assert executor.usage(limited)["model_calls"] == 0


@pytest.mark.parametrize("prompt,tokens", ((-1, 128), (10, -1), (True, 128), (10, True)))
def test_invalid_budget_values_cannot_reduce_reservations(tmp_path, prompt, tokens):
    store = executor.TrialStore(tmp_path, task(), "b" * 64)
    with pytest.raises((executor.ExecutionError, ValueError)):
        store.reserve_call(prompt_bytes=prompt, max_tokens=tokens)


class SyntheticOperations:
    """Typed synthetic receipts; no real model/EDA/PPA observation is produced."""

    stage_wall = 100

    def __init__(self, tmp_path, store, *, fail_generate=False, physical_run=None):
        self.store = store
        self.stage_wall = store.task["max_eda_wall_seconds"] / (store.task["max_attempts"] * 3)
        self.counts = Counter()
        self.feedback = []
        self.fail_generate = fail_generate
        self.physical_run = physical_run
        config = _configuration(tmp_path / "reference")
        self.context = load_design_context(config.manifest, config.baseline_report)

    def generate(self, root, feedback):
        self.counts["generate"] += 1
        self.feedback.append(feedback)
        self.store.reserve_call(prompt_bytes=20, max_tokens=128)
        usage_path = root / "SYNTHETIC_TEST-usage.json"
        executor.write_new(usage_path, {"kind": ORIGIN})
        self.store.append(
            "MODEL_CALL_FINISHED",
            usage={"prompt_tokens": 10, "completion_tokens": 20},
            artifacts=self.store.refs([usage_path]),
        )
        if self.fail_generate:
            response = {"status": "INFERENCE_FAILED", "error_code": "SYNTHETIC_TEST_FAILURE"}
            path = root / "inference_failure.json"
            executor.write_new(path, response)
            return response, [path]
        cid = f"{self.counts['generate']:012x}"
        candidate = root / cid / "candidate.v"
        candidate.parent.mkdir(parents=True)
        candidate.write_text(f"module verified_counter_12; wire x_{cid}; endmodule\n")
        proposal = CandidateProposal(
            candidate_id=cid,
            model=self.store.task["model"],
            reference_module="verified_counter_12",
            reference_rtl=self.context.golden_rtl_files[0].path,
            spec_path=self.context.specification.path,
            baseline_report=self.context.baseline_report.path,
            rtl_path=str(candidate),
            hypothesis="SYNTHETIC_TEST",
            parent_sha256=self.context.golden_rtl_files[0].sha256,
            spec_sha256=self.context.specification.sha256,
            baseline_report_sha256=self.context.baseline_report.sha256,
            candidate_sha256=executor.digest(candidate),
            learning_feedback_sha256=executor._hash(feedback.encode()) if feedback else None,
            finish_reason="stop",
            repair_count=0,
            preflight_status="PASS",
            preflight_error=None,
            validation_errors=[],
            status="GENERATED_PREFLIGHT_PASSED",
        )
        path = candidate.parent / "proposal.json"
        path.write_text(proposal.model_dump_json())
        return proposal.model_dump(mode="json"), [path, candidate]

    def recover_generation(self, root):
        return None

    def _evaluation(self, proposal, index, *, physical=False):
        policy = EvaluationPolicy(
            require_physical_ppa_for_eligibility=physical,
            total_timeout_seconds=self.stage_wall,
            enabled_stages=(*EvaluationPolicy().enabled_stages, "physical_ppa")
            if physical
            else EvaluationPolicy().enabled_stages,
            required_gates=(*EvaluationPolicy().required_gates, "generic_synthesis", "physical_ppa")
            if physical
            else (*EvaluationPolicy().required_gates, "generic_synthesis"),
        )
        request, root = build_evaluation_request(
            proposal,
            context=self.context,
            policy=policy,
            campaign_id=self.store.task["trial_id"],
            evaluation_id=f"physical-{index}" if physical else f"local-a{index:02d}",
        )
        raw = root / "SYNTHETIC_TEST-evidence.json"
        if not raw.exists():
            executor.write_new(raw, {"kind": ORIGIN, "not_hardware_measurement": True})
        evidence = artifact_ref(raw)
        comparisons = {}
        if physical:
            # These values exist solely in temporary synthetic schema fixtures.
            for name, unit in (
                ("final_stdcell_area_um2", "um2"),
                ("setup_wns_ns", "ns"),
                ("hold_wns_ns", "ns"),
                ("estimated_fmax_mhz", "MHz"),
                ("estimated_power_mw", "mW"),
            ):
                metric = MetricResult(
                    status="MEASURED",
                    value=1,
                    unit=unit,
                    endpoint="post_route",
                    method=ORIGIN,
                    settings_sha256="d" * 64,
                    evidence=evidence,
                )
                comparisons[name] = MetricComparison(
                    status="COMPARABLE",
                    baseline=metric,
                    candidate=metric,
                    absolute_change=0,
                    relative_change_pct=0,
                )
        oracle = root / "evaluations" / request.evaluation_id / "evidence" / "oracle.json"
        executor.write_new(
            oracle,
            {
                "testbench_top": "tb",
                "success_marker": "SYNTHETIC_ONLY",
                "testbench_hashes": [r.sha256 for r in self.context.testbenches],
            },
        )
        result = EvaluationResult(
            request=request,
            evaluation_id=request.evaluation_id,
            campaign_id=request.campaign_id,
            attempt_id=request.attempt_id,
            candidate_id=request.candidate.candidate_id,
            design_id=self.context.design_id,
            created_at_utc=datetime.now(timezone.utc),
            overall_status="ELIGIBLE" if physical else "VERIFIED",
            stages={name: StageResult(status="PASS") for name in policy.enabled_stages},
            formal_equivalence=FormalResult(status="PROVED", engine=ORIGIN),
            ppa_comparison=PPAComparison(metrics=comparisons) if physical else None,
            evidence=(evidence, artifact_ref(oracle)),
        )
        path = root / "evaluations" / request.evaluation_id / "evaluation.json"
        executor.write_new(path, result.model_dump(mode="json"))
        return path, result

    def evaluate(self, proposal, index):
        self.counts["evaluate"] += 1
        path, result = self._evaluation(proposal, index)
        return {
            "evaluation_path": str(path),
            "overall_status": result.overall_status,
            "formal_status": result.formal_equivalence.status,
        }, [path]

    def recover_evaluation(self, proposal, index):
        return None

    def learn(self, proposal, evaluation):
        self.counts["learn"] += 1
        record, path = LearningEngine().learn(
            proposal_path=proposal, evaluation_path=evaluation, candidate_root=proposal.parent
        )
        return {
            "learning_path": str(path),
            "learning_sha256": executor.digest(path),
            "evaluation_id": record.evaluation_id,
        }, [path]

    def recover_physical(self, proposal):
        self.counts["recover_physical"] += 1
        raise executor.ExecutionError("SYNTHETIC_TEST: no confirmed remote run to reconcile")

    def physical(self, proposal):
        self.counts["physical"] += 1
        path, result = self._evaluation(proposal, self.counts["physical"], physical=True)
        coordinator = RTLOptCoordinator(
            campaign_id=self.store.task["trial_id"],
            context=self.context,
            policy=result.request.policy,
            output_dir=proposal.parent.parent,
            testbench_top="tb",
            success_marker="SYNTHETIC_ONLY",
            max_iterations=2,
        )
        attachment = coordinator.attach_completed_evaluation(path)
        lesson_path = (
            proposal.parent / "learning" / attachment.learning.evaluation_id / "learning.json"
        )
        return {
            "run_id": self.physical_run or str(100 + self.counts["physical"]),
            "physical_selection": "NO_GAIN",
            "evaluation_path": str(path),
            "learning_path": str(lesson_path),
            "learning_sha256": executor.digest(lesson_path),
            "evaluation_id": result.evaluation_id,
        }, [path, lesson_path]


@pytest.mark.parametrize("arm", ("single_shot", "local_feedback", "physical_feedback"))
def test_equal_physical_scoring_and_feedback_blinding(arm, tmp_path):
    store = executor.TrialStore(tmp_path / "results", task(arm=arm), "b" * 64)
    operations = SyntheticOperations(tmp_path, store)
    result = runtime.execute_trial(store, operations, origin=ORIGIN)
    assert result["status"] == "COMPLETED", result["blockers"]
    assert operations.counts["physical"] == 2
    assert operations.feedback[0] is None
    if arm == "single_shot":
        assert operations.feedback[1] is None
    else:
        assert operations.feedback[1]
        source = result["attempts"][1]["feedback_source"]
        assert executor.digest(Path(source["path"])) == source["sha256"]
        assert ("physical-1" in source["path"]) == (arm == "physical_feedback")
    assert result["confirmatory_eligible"] is False
    assert result["any_verified_ppa_improvement"] is None
    assert result["model_calls"] == 2
    resumed = runtime.execute_trial(
        executor.TrialStore(store.root, store.task, "b" * 64), operations, origin=ORIGIN
    )
    assert resumed["status"] == "COMPLETED"
    assert operations.counts["generate"] == operations.counts["physical"] == 2


def test_physical_intents_and_model_budget_enforce_fixed_limits(tmp_path):
    store = executor.TrialStore(
        tmp_path / "results", task(max_physical_runs_for_scoring=1), "b" * 64
    )
    operations = SyntheticOperations(tmp_path, store)
    result = runtime.execute_trial(store, operations, origin=ORIGIN)
    assert result["physical_runs_reserved"] == result["physical_scoring_runs"] == 1
    assert operations.counts["physical"] == 1


def test_inference_failures_are_attempts_not_missing_successes(tmp_path):
    store = executor.TrialStore(tmp_path / "results", task(), "b" * 64)
    operations = SyntheticOperations(tmp_path, store, fail_generate=True)
    result = runtime.execute_trial(store, operations, origin=ORIGIN)
    assert len(result["attempts"]) == 2
    assert all(r["generation_status"] == "INFERENCE_FAILED" for r in result["attempts"])
    assert operations.counts["evaluate"] == operations.counts["physical"] == 0
    assert result["any_verified_ppa_improvement"] is None


def test_cross_trial_and_within_trial_run_reuse_is_rejected(tmp_path):
    root = tmp_path / "results"
    first = executor.TrialStore(root, task(), "b" * 64)
    ops1 = SyntheticOperations(tmp_path / "one", first, physical_run="999")
    one = runtime.execute_trial(first, ops1, origin=ORIGIN)
    assert one["status"] != "COMPLETED"
    assert one["physical_scoring_runs"] == 1
    second = executor.TrialStore(root, task(trial="b" * 20), "b" * 64)
    ops2 = SyntheticOperations(tmp_path / "two", second, physical_run="999")
    two = runtime.execute_trial(second, ops2, origin=ORIGIN)
    assert two["status"] != "COMPLETED"
    assert two["physical_scoring_runs"] == 0


def test_modified_feedback_hash_rejected_before_subsequent_generation(tmp_path):
    store = executor.TrialStore(tmp_path / "results", task(arm="local_feedback"), "b" * 64)
    operations = SyntheticOperations(tmp_path, store)
    original = operations.learn

    def corrupted(proposal, evaluation):
        result, paths = original(proposal, evaluation)
        result["learning_sha256"] = "f" * 64
        return result, paths

    operations.learn = corrupted
    result = runtime.execute_trial(store, operations, origin=ORIGIN)
    assert result["status"] != "COMPLETED"
    assert operations.counts["generate"] == 1


def test_physical_feedback_rejects_local_only_lesson_and_local_arm_rejects_physical(tmp_path):
    store = executor.TrialStore(tmp_path / "results", task(), "b" * 64)
    operations = SyntheticOperations(tmp_path, store)
    generated, _ = operations.generate(tmp_path / "generated", None)
    proposal = Path(generated["rtl_path"]).parent / "proposal.json"
    evaluation, _ = operations.evaluate(proposal, 1)
    local, _ = operations.learn(proposal, Path(evaluation["evaluation_path"]))
    with pytest.raises(executor.ExecutionError, match="post-route"):
        runtime.selected_feedback("physical_feedback", None, local)
    physical, _ = operations.physical(proposal)
    with pytest.raises(executor.ExecutionError, match="Local arm"):
        runtime.selected_feedback("local_feedback", physical, None)
    # Blinding must not inspect or leak either record, even if they are invalid.
    assert runtime.selected_feedback("single_shot", {"untrusted": True}, {"untrusted": True}) == (
        None,
        None,
    )


@pytest.mark.parametrize("target", ("candidate", "evidence"))
def test_local_feedback_rejects_changed_candidate_or_source_artifact(tmp_path, target):
    store = executor.TrialStore(tmp_path / "results", task(), "b" * 64)
    operations = SyntheticOperations(tmp_path, store)
    generated, _ = operations.generate(tmp_path / "generated", None)
    proposal = Path(generated["rtl_path"]).parent / "proposal.json"
    evaluation, _ = operations.evaluate(proposal, 1)
    local, _ = operations.learn(proposal, Path(evaluation["evaluation_path"]))
    if target == "candidate":
        Path(generated["rtl_path"]).write_text("module altered; endmodule")
    else:
        (proposal.parent / "SYNTHETIC_TEST-evidence.json").write_text("tampered")
    with pytest.raises((executor.ExecutionError, ValueError, RuntimeError)):
        runtime.selected_feedback("local_feedback", local, None)


def test_recovered_evaluation_binds_candidate_context_and_exact_request(tmp_path):
    store = executor.TrialStore(tmp_path / "results", task(), "b" * 64)
    operations = SyntheticOperations(tmp_path, store)
    generated, _ = operations.generate(tmp_path / "generated", None)
    proposal = Path(generated["rtl_path"]).parent / "proposal.json"
    operations.evaluate(proposal, 1)
    live = object.__new__(runtime.LiveOperations)
    for name, value in {
        "context": operations.context,
        "task": store.task,
        "stage_wall": operations.stage_wall,
        "top": "tb",
        "marker": "SYNTHETIC_ONLY",
        "is_experiment_d": True,
    }.items():
        setattr(live, name, value)
    recovered = live.recover_evaluation(proposal, 1)
    assert recovered[0]["formal_status"] == "PROVED"  # SYNTHETIC_TEST fixture only.
    Path(generated["rtl_path"]).write_text("module changed_after_evaluation; endmodule")
    with pytest.raises((executor.ExecutionError, ValueError)):
        live.recover_evaluation(proposal, 1)


def test_unexpected_failure_preserves_attempt_and_unknown_usage(tmp_path):
    store = executor.TrialStore(tmp_path / "results", task(), "b" * 64)
    operations = SyntheticOperations(tmp_path, store)

    def unexpected(root, feedback):
        store.reserve_call(prompt_bytes=20, max_tokens=128)
        raise KeyError("SYNTHETIC_TEST malformed provider response")

    operations.generate = unexpected
    result = runtime.execute_trial(store, operations, origin=ORIGIN)
    assert result["status"] == "INCOMPLETE"
    assert result["attempts_consumed"] == 1
    assert result["attempts"][0]["generation_status"] == "INTERRUPTED_OR_FAILED"
    assert result["model_calls"] == 1
    assert result["total_tokens"] is None
    assert result["confirmatory_eligible"] is False
    assert store.events[-1]["event"] == "STOPPED"


def test_wall_budget_reservation_cannot_reset_on_resume(tmp_path):
    store = executor.TrialStore(tmp_path / "results", task(max_eda_wall_seconds=10), "b" * 64)
    operations = SyntheticOperations(tmp_path, store)
    operations.stage_wall = 6
    first = runtime.execute_trial(store, operations, origin=ORIGIN)
    assert first["status"] == "INCOMPLETE"
    assert first["reserved_execution_wall_seconds"] == 6
    calls = dict(operations.counts)
    resumed = runtime.execute_trial(
        executor.TrialStore(store.root, store.task, "b" * 64), operations, origin=ORIGIN
    )
    assert resumed["reserved_execution_wall_seconds"] == 6
    assert dict(operations.counts) == calls


def test_tampered_prior_evidence_invalidates_completed_projection(tmp_path):
    store = executor.TrialStore(tmp_path / "results", task(), "b" * 64)
    operations = SyntheticOperations(tmp_path, store)
    first = runtime.execute_trial(store, operations, origin=ORIGIN)
    assert first["status"] == "COMPLETED"
    original_counts = dict(operations.counts)
    proposal = Path(first["attempts"][0]["proposal_path"])
    (proposal.parent / "candidate.v").write_text("tampered after a completed trial")
    resumed = runtime.execute_trial(
        executor.TrialStore(store.root, store.task, "b" * 64), operations, origin=ORIGIN
    )
    assert resumed["status"] == "INCOMPLETE"
    assert resumed["confirmatory_eligible"] is False
    persisted = executor.read(store.root / "trials" / f"{store.task['trial_id']}.json")
    assert persisted["status"] == "INCOMPLETE"
    assert dict(operations.counts) == original_counts


@pytest.mark.parametrize(
    "stage,run_id,allowed",
    (
        ("MISSING", None, False),
        ("NEW", None, False),
        ("VERIFIED", None, False),
        ("PUBLISHED", None, False),
        ("DISPATCH_INTENT", None, False),
        ("DISPATCHED", None, False),
        ("DISPATCHED", 123, True),
        ("DOWNLOADED", 123, True),
        ("ATTACHED", 123, True),
    ),
)
def test_live_physical_recovery_requires_confirmed_run_identity(
    tmp_path, monkeypatch, stage, run_id, allowed
):
    proposal = tmp_path / "candidate" / "proposal.json"
    proposal.parent.mkdir()
    live = object.__new__(runtime.LiveOperations)
    live.task = {"trial_id": "a" * 20}
    session = (
        proposal.parent
        / "physical_automation"
        / (live.task["trial_id"] + "-physical")
        / "session.json"
    )
    if stage != "MISSING":
        session.parent.mkdir(parents=True)
        session.write_text(
            json.dumps({"stage": stage, "run_id": run_id, "published_sha": "a" * 40})
        )
    calls = []

    def physical(self, candidate):
        calls.append(candidate)
        return {"run_id": 123}, []

    monkeypatch.setattr(runtime.LiveOperations, "physical", physical)
    if allowed:
        assert live.recover_physical(proposal)[0]["run_id"] == 123
        assert calls == [proposal]
    else:
        with pytest.raises(executor.ExecutionError, match="physical|Physical"):
            live.recover_physical(proposal)
        assert calls == []


def test_interrupted_physical_intent_never_redispatches_on_trial_resume(tmp_path):
    store = executor.TrialStore(tmp_path / "results", task(), "b" * 64)
    ops = SyntheticOperations(tmp_path, store)
    original = ops.physical

    def interrupted_after_dispatch(proposal):
        ops.counts["physical"] += 1
        raise RuntimeError("SYNTHETIC_TEST: remote dispatch may have succeeded")

    ops.physical = interrupted_after_dispatch
    first = runtime.execute_trial(store, ops, origin=ORIGIN)
    assert first["status"] == "INCOMPLETE"
    assert first["physical_runs_reserved"] == 1
    assert ops.counts["physical"] == 1

    ops.physical = original
    resumed = runtime.execute_trial(
        executor.TrialStore(store.root, store.task, "b" * 64), ops, origin=ORIGIN
    )
    assert resumed["status"] == "INCOMPLETE"
    assert resumed["physical_runs_reserved"] == 1
    assert resumed["confirmatory_eligible"] is False
    assert ops.counts["physical"] == 1
    assert ops.counts["recover_physical"] == 1


def test_generation_recovery_requires_complete_hash_bound_provenance(tmp_path):
    store = executor.TrialStore(tmp_path / "results", task(), "b" * 64)
    ops = SyntheticOperations(tmp_path, store)
    root = store.root / "work" / store.task["trial_id"] / "a01"
    generated, _ = ops.generate(root, None)
    proposal_path = Path(generated["rtl_path"]).parent / "proposal.json"
    live = object.__new__(runtime.LiveOperations)
    live.context, live.task = ops.context, store.task
    # An interrupted write after proposal.json must neither resume an incomplete
    # generation nor call the paid Designer endpoint again.
    assert live.recover_generation(root) is None
    calls = proposal_path.parent / "inference_calls.json"
    executor.write_new(
        calls,
        {
            "candidate_id": generated["candidate_id"],
            "candidate_sha256": generated["candidate_sha256"],
            "requested_model": generated["model"],
            "inference_complete": True,
        },
    )
    executor.write_new(
        proposal_path.parent / "run_metadata.json",
        {
            "candidate_id": generated["candidate_id"],
            "inference_calls_sha256": executor.digest(calls),
        },
    )
    assert live.recover_generation(root)[0] == generated
    Path(generated["rtl_path"]).write_text("tampered candidate")
    with pytest.raises(executor.ExecutionError, match="immutable provenance"):
        live.recover_generation(root)


def test_live_glm_reflection_and_resume_use_one_metered_call(tmp_path, monkeypatch):
    monkeypatch.setenv("RTLOPT_LEARNER_API_KEY", "test-only-key")
    store = executor.TrialStore(tmp_path / "results", task(arm="local_feedback"), "b" * 64)
    ops = SyntheticOperations(tmp_path, store)
    root = store.root / "work" / store.task["trial_id"] / "a01"
    generated, _ = ops.generate(root, None)
    proposal = Path(generated["rtl_path"]).parent / "proposal.json"
    evaluated, _ = ops.evaluate(proposal, 1)
    evaluation = Path(evaluated["evaluation_path"])
    ops.learn(proposal, evaluation)
    live = object.__new__(runtime.LiveOperations)
    live.task, live.store, live.stage_wall = store.task, store, 675
    live.learner = {
        "model": "z-ai/glm-5.3",
        "endpoint": "https://openrouter.ai/api/v1",
        "provider": "wafer/us",
        "max_output_tokens": 2048,
        "api_timeout_seconds": 300,
        "send_seed": True,
    }
    calls = []

    class FakeChat:
        def __init__(self, settings):
            assert settings.model == "z-ai/glm-5.3"
            assert settings.key_env == "RTLOPT_LEARNER_API_KEY"
            assert settings.openrouter_provider == "wafer/us"
            assert settings.send_seed is True
            assert settings.seed == 11
            assert settings.timeout_seconds == 300

        def generate(self, **kwargs):
            evidence = json.loads(kwargs["user_prompt"])
            assert evidence["physical_metric_deltas"] == {}
            calls.append(kwargs)
            return (
                json.dumps(
                    {
                        "diagnosis": "Local gates pass with no physical evidence.",
                        "lesson": "Only equivalence was tested in this fixture.",
                        "next_transformation": "Factor repeated comparator terms before mapping.",
                        "risk": "Preserve reset and wraparound cycle behavior.",
                    }
                ),
                "stop",
                {
                    "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                    "model_requested": "z-ai/glm-5.3",
                    "model_returned": "z-ai/glm-5.3",
                    "provider_actual": "wafer/us",
                    "cost_usd": 0,
                },
            )

    monkeypatch.setattr(runtime, "OpenAICompatibleChat", FakeChat)
    reflected, _ = live.reflect(proposal, evaluation, "local-a01")
    feedback, source = runtime.selected_feedback("local_feedback", reflected, None)
    assert "UNVERIFIED_REFLECTIVE_STRATEGY" in feedback
    assert source["sha256"] == reflected["feedback_sha256"]
    recovered, _ = live.recover_reflection(proposal, evaluation, "local-a01")
    assert recovered == reflected
    assert len(calls) == 1
    assert executor.usage(store)["role_usage"]["learner"] == {
        "model": "z-ai/glm-5.3",
        "calls": 1,
        "tokens": 150,
    }
