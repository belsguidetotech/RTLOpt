"""Test mandatory evidence-bound LLM reflection."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import agents.reflective_learner as reflection
from agents.reflective_learner import ReflectiveConfig, ReflectiveLearner


class FakeChat:
    def __init__(self, payload=None, finish="stop"):
        self.calls = 0
        self.payload = payload or {
            "diagnosis": "A different numeric format is not new mapped hardware.",
            "next_transformation": "Factor next-state logic to reduce mux depth.",
            "risk": "Added fanout could worsen timing and requires formal proof.",
        }
        self.finish = finish

    def generate(self, **kwargs):
        self.calls += 1
        return json.dumps(self.payload), self.finish, {"usage": {"total_tokens": 41}}


def config():
    return ReflectiveConfig(
        model="research/reasoner",
        base_url="https://api.example.com/v1",
        provider=None,
        seed=11,
        max_tokens=1024,
    )


def inputs(tmp_path: Path, monkeypatch):
    root = tmp_path
    cid = "a31cdb86bcca"

    candidate = root / cid / "candidate.v"
    candidate.parent.mkdir()
    candidate.write_text("module fsm; endmodule\n")

    golden = root / "golden.v"
    golden.write_text("module fsm; endmodule\n")

    evaluation = candidate.parent / "evaluations" / "f-eval" / "evaluation.json"
    evaluation.parent.mkdir(parents=True)
    evaluation.write_text("{}")

    def ref(path):
        return NS(
            path=str(path),
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )

    ev = NS(
        candidate_id=cid,
        evaluation_id="f-eval",
        overall_status="ELIGIBLE",
        formal_equivalence=NS(status="PROVED", counterexample=None),
        stages={
            "physical_ppa": NS(status="PASS", reason=None, log=None),
            "compilation": NS(status="PASS", reason=None, log=None),
        },
        ppa_comparison=NS(
            metrics={
                "setup_wns_ns": NS(
                    status="COMPARABLE",
                    absolute_change=-0.00387,
                )
            }
        ),
        request=NS(
            candidate=NS(rtl_files=[ref(candidate)]),
            design_context=NS(
                top_module="fsm",
                golden_rtl_files=[ref(golden)],
            ),
        ),
    )

    monkeypatch.setattr(
        reflection.EvaluationResult,
        "model_validate_json",
        lambda _: ev,
        raising=False,
    )

    monkeypatch.setattr(
        reflection,
        "sha256_file",
        lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(),
    )

    return evaluation, ev


def read_receipt(root, phase):
    path = root / "a31cdb86bcca" / "reflections" / f"campaign-xyz-{phase}.json"
    return json.loads(path.read_text())


def test_accepts_bounded_llm_strategy_and_audits(tmp_path, monkeypatch):
    eval_path, _ = inputs(tmp_path, monkeypatch)
    chat = FakeChat()

    feedback = ReflectiveLearner(config(), chat=chat).refine(
        evaluation_path=eval_path,
        deterministic_feedback="Measured timing regression.",
        output_dir=tmp_path,
        campaign_id="campaign-xyz",
        phase="physical",
    )

    assert "UNVERIFIED_REFLECTIVE_STRATEGY" in feedback
    assert "Measured timing regression" in feedback
    assert len(feedback) <= 2048

    audit = read_receipt(tmp_path, "physical")

    assert audit["status"] == "REFLECTION_ACCEPTED"
    assert audit["inference"]["usage"]["total_tokens"] == 41
    assert "golden_rtl" not in audit
    assert chat.calls == 1

    assert audit["feedback_sha256"] == hashlib.sha256(feedback.encode("utf-8")).hexdigest()


def test_truncation_fails_with_an_audit(tmp_path, monkeypatch):
    eval_path, _ = inputs(tmp_path, monkeypatch)
    chat = FakeChat(finish="length")

    with pytest.raises(
        reflection.ReflectionError,
        match="Required LLM reflection failed",
    ):
        ReflectiveLearner(config(), chat=chat).refine(
            evaluation_path=eval_path,
            deterministic_feedback=("Preserve the deterministic gate verdict."),
            output_dir=tmp_path,
            campaign_id="campaign-xyz",
            phase="local",
        )

    audit = read_receipt(tmp_path, "local")

    assert audit["status"] == "REFLECTION_FAILED"
    assert audit["failure_code"] == "TRUNCATED"
    assert audit["strategy"] is None
    assert chat.calls == 1


def test_candidate_hash_mismatch_refuses_model_call(tmp_path, monkeypatch):
    eval_path, _ = inputs(tmp_path, monkeypatch)

    (tmp_path / "a31cdb86bcca" / "candidate.v").write_text("changed RTL")

    chat = FakeChat()

    with pytest.raises(
        reflection.ReflectionError,
        match="Candidate bytes changed",
    ):
        ReflectiveLearner(config(), chat=chat).refine(
            evaluation_path=eval_path,
            deterministic_feedback="Verified data",
            output_dir=tmp_path,
            campaign_id="campaign-xyz",
            phase="local",
        )

    assert chat.calls == 0


def test_inference_failure_is_audited_and_raises(tmp_path, monkeypatch):
    eval_path, _ = inputs(tmp_path, monkeypatch)

    class FailingChat:
        def generate(self, **kwargs):
            raise reflection.InferenceError("Mock provider unavailable")

    with pytest.raises(
        reflection.ReflectionError,
        match="Required LLM reflection failed",
    ):
        ReflectiveLearner(config(), chat=FailingChat()).refine(
            evaluation_path=eval_path,
            deterministic_feedback="Use verified gate evidence.",
            output_dir=tmp_path,
            campaign_id="campaign-xyz",
            phase="initial",
        )

    audit = read_receipt(tmp_path, "initial")

    assert audit["status"] == "REFLECTION_FAILED"
    assert audit["failure_type"] == "InferenceError"
    assert audit["strategy"] is None


def test_failed_simulation_hashed_log_reaches_strategy_prompt(tmp_path, monkeypatch):
    eval_path, ev = inputs(tmp_path, monkeypatch)

    ev.overall_status = "REJECTED"
    ev.formal_equivalence.status = "NOT_RUN"
    ev.ppa_comparison = None

    log = tmp_path / "a31cdb86bcca" / "evaluations" / "f-eval" / "simulation_run.log"

    log.write_text("FSM_MISMATCH step=0 got=01/1 want=00/0\n")

    ev.stages["functional_simulation"] = NS(
        status="FAIL",
        reason=None,
        log=NS(
            path=str(log),
            sha256=hashlib.sha256(log.read_bytes()).hexdigest(),
        ),
    )

    class RecordingChat(FakeChat):
        def generate(self, **kwargs):
            self.user_prompt = kwargs["user_prompt"]
            return super().generate(**kwargs)

    chat = RecordingChat()

    ReflectiveLearner(config(), chat=chat).refine(
        evaluation_path=eval_path,
        deterministic_feedback=("Simulation failed; preserve reference behavior."),
        output_dir=tmp_path,
        campaign_id="campaign-xyz",
        phase="local",
    )

    assert "FSM_MISMATCH step=0 got=01/1 want=00/0" in chat.user_prompt

    receipt = read_receipt(tmp_path, "local")

    assert receipt["status"] == "REFLECTION_ACCEPTED"
    assert "FSM_MISMATCH" not in json.dumps(receipt)
    assert chat.calls == 1


@pytest.mark.parametrize("tamper", [False, True])
def test_formal_trace_reaches_learner_only_with_matching_hash(tmp_path, monkeypatch, tamper):
    eval_path, ev = inputs(tmp_path, monkeypatch)
    ev.overall_status = "UNVERIFIED"
    ev.formal_equivalence.status = "INCONCLUSIVE"
    ev.ppa_comparison = None
    ev.stages.pop("physical_ppa")
    ev.stages["formal_equivalence"] = NS(status="INCONCLUSIVE", reason=None, log=None)
    trace = eval_path.parent / "trace.vcd"
    trace.write_text("$comment SYNTHETIC_DIAGNOSTIC $end\n")
    digest = hashlib.sha256(trace.read_bytes()).hexdigest()
    ev.formal_equivalence.counterexample = NS(path=str(trace), sha256=digest)
    if tamper:
        trace.write_text("changed trace")

    class RecordingChat(FakeChat):
        def generate(self, **kwargs):
            self.user_prompt = kwargs["user_prompt"]
            return super().generate(**kwargs)

    chat = RecordingChat()
    learner = ReflectiveLearner(config(), chat=chat)
    kwargs = dict(
        evaluation_path=eval_path,
        deterministic_feedback="Formal proof is inconclusive; inspect the diagnostic.",
        output_dir=tmp_path,
        campaign_id="campaign-xyz",
        phase="local",
    )
    if tamper:
        with pytest.raises(ValueError, match="Formal diagnostic bytes changed"):
            learner.refine(**kwargs)
        assert chat.calls == 0
        return
    learner.refine(**kwargs)
    prompt = json.loads(chat.user_prompt)
    assert prompt["formal_status"] == "INCONCLUSIVE"
    assert prompt["formal_diagnostic"]["kind"] == "TOOL_TRACE_UNREPLAYED"
    assert "SYNTHETIC_DIAGNOSTIC" in prompt["formal_diagnostic"]["prefix"]
    assert prompt["formal_diagnostic"]["sha256"] == digest
    receipt = read_receipt(tmp_path, "local")
    assert receipt["outcome_evidence"]["formal_diagnostic_sha256"] == digest
    assert "SYNTHETIC_DIAGNOSTIC" not in json.dumps(receipt)
    assert chat.calls == 1


class FormatCorrectionChat:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        event = {
            "usage": {"total_tokens": 41 * len(self.calls)},
            "cost_usd": 0.01 * len(self.calls),
            "latency_seconds": len(self.calls),
        }
        return response, "stop", event


def test_format_correction_audits_both_calls_without_changing_evidence(tmp_path, monkeypatch):
    eval_path, _ = inputs(tmp_path, monkeypatch)
    chat = FormatCorrectionChat(["not standalone JSON", json.dumps(FakeChat().payload)])
    learner = ReflectiveLearner(config(), chat=chat)
    kwargs = dict(
        evaluation_path=eval_path,
        deterministic_feedback="Keep the actual evaluation verdict.",
        output_dir=tmp_path,
        campaign_id="campaign-xyz",
        phase="local",
    )

    feedback = learner.refine(**kwargs)
    receipt = read_receipt(tmp_path, "local")
    calls = reflection.reflection_inference_events(receipt)
    assert receipt["status"] == "REFLECTION_ACCEPTED"
    assert len(calls) == len(chat.calls) == 2
    assert calls == [a["inference"] for a in receipt["inference_attempts"]]
    assert receipt["inference"] == calls[-1]
    assert receipt["inference_attempts"][0]["failure_code"] == "INVALID_JSON"
    assert receipt["inference_attempts"][1]["validation_status"] == "ACCEPTED"
    assert chat.calls[0]["user_prompt"] == chat.calls[1]["user_prompt"]
    assert chat.calls[0]["max_tokens"] == chat.calls[1]["max_tokens"]
    assert "INVALID_JSON" in chat.calls[1]["system_prompt"]
    assert "not standalone JSON" not in chat.calls[1]["system_prompt"]
    assert "UNVERIFIED_REFLECTIVE_STRATEGY" in feedback

    from scripts.benchmark.grade import inference_totals

    totals = inference_totals(calls)
    assert totals["recorded_inference_calls"] == 2
    assert totals["recorded_total_tokens"] == 123
    assert totals["recorded_cost_usd"] == pytest.approx(0.03)
    assert totals["recorded_latency_seconds"] == 3
    assert learner.refine(**kwargs) == feedback
    assert len(chat.calls) == 2


@pytest.mark.parametrize("second", ["still invalid", "{broken", "[]"])
def test_format_correction_exhaustion_remains_fail_closed(tmp_path, monkeypatch, second):
    eval_path, _ = inputs(tmp_path, monkeypatch)
    chat = FormatCorrectionChat(["invalid JSON", second])
    learner = ReflectiveLearner(config(), chat=chat)
    kwargs = dict(
        evaluation_path=eval_path,
        deterministic_feedback="Preserve gate outcome.",
        output_dir=tmp_path,
        campaign_id="campaign-xyz",
        phase="local",
    )
    with pytest.raises(reflection.ReflectionError, match="Required LLM reflection failed"):
        learner.refine(**kwargs)
    receipt = read_receipt(tmp_path, "local")
    assert receipt["status"] == "REFLECTION_FAILED"
    assert receipt["strategy"] is None
    assert len(chat.calls) == len(receipt["inference_attempts"]) == 2
    assert all(a["validation_status"] == "REJECTED" for a in receipt["inference_attempts"])
    with pytest.raises(reflection.ReflectionError, match="Required LLM reflection failed"):
        learner.refine(**kwargs)
    assert len(chat.calls) == 2
    assert read_receipt(tmp_path, "local") == receipt


def test_correction_provider_error_retains_first_response(tmp_path, monkeypatch):
    eval_path, _ = inputs(tmp_path, monkeypatch)
    error = reflection.InferenceError("Unavailable", event={"outcome": "TIMEOUT"})
    chat = FormatCorrectionChat(["not JSON", error])
    with pytest.raises(reflection.ReflectionError, match="Required LLM reflection failed"):
        ReflectiveLearner(config(), chat=chat).refine(
            evaluation_path=eval_path,
            deterministic_feedback="Preserve gate outcome.",
            output_dir=tmp_path,
            campaign_id="campaign-xyz",
            phase="local",
        )
    receipt = read_receipt(tmp_path, "local")
    assert receipt["status"] == "REFLECTION_FAILED"
    assert receipt["failure_code"] == "INFERENCE_ERROR"
    assert receipt["inference_attempts"][0]["failure_code"] == "INVALID_JSON"
    assert receipt["inference_attempts"][0]["inference"]["usage"]["total_tokens"] == 41
    assert receipt["inference_attempts"][1]["inference"] == error.event
    assert len(chat.calls) == 2


def test_reflection_inference_audit_rejects_unbound_or_unauthorized_retry():
    first = {"usage": {"total_tokens": 10}}
    final = {"usage": {"total_tokens": 20}}
    receipt = {
        "inference": final,
        "inference_attempts": [
            {"inference": first, "validation_status": "REJECTED", "failure_code": "INVALID_JSON"},
            {"inference": final, "validation_status": "ACCEPTED", "failure_code": None},
        ],
    }
    assert reflection.reflection_inference_events(receipt) == [first, final]
    assert reflection.reflection_inference_events({"inference": final}) == [final]
    receipt["inference_attempts"][0]["failure_code"] = "TRUNCATED"
    with pytest.raises(ValueError, match="not authorized"):
        reflection.reflection_inference_events(receipt)
    receipt["inference_attempts"][0]["failure_code"] = "INVALID_JSON"
    receipt["inference"] = first
    with pytest.raises(ValueError, match="differs"):
        reflection.reflection_inference_events(receipt)
