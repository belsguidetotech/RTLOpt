"""Reflective strategies never replace deterministic verified labels or PPA evidence."""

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
            "next_transformation": "Factor next-state combinational logic to reduce mux depth.",
            "risk": "Added fanout could worsen the critical path and needs formal proof.",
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
        return NS(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    ev = NS(
        candidate_id=cid,
        evaluation_id="f-eval",
        overall_status="ELIGIBLE",
        formal_equivalence=NS(status="PROVED"),
        stages={
            "physical_ppa": NS(status="PASS", reason=None, log=None),
            "compilation": NS(status="PASS", reason=None, log=None),
        },
        ppa_comparison=NS(
            metrics={"setup_wns_ns": NS(status="COMPARABLE", absolute_change=-0.00387)}
        ),
        request=NS(
            candidate=NS(rtl_files=[ref(candidate)]),
            design_context=NS(top_module="fsm", golden_rtl_files=[ref(golden)]),
        ),
    )
    monkeypatch.setattr(
        reflection.EvaluationResult, "model_validate_json", lambda _: ev, raising=False
    )
    monkeypatch.setattr(
        reflection, "sha256_file", lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
    )
    return evaluation, ev


def test_accepts_bounded_llm_strategy_and_audits(tmp_path, monkeypatch):
    eval_path, _ = inputs(tmp_path, monkeypatch)
    chat = FakeChat()
    new = ReflectiveLearner(config(), chat=chat).refine(
        evaluation_path=eval_path,
        deterministic_feedback="Measured timing regression.",
        output_dir=tmp_path,
        campaign_id="campaign-xyz",
        phase="physical",
    )
    assert "UNVERIFIED_REFLECTIVE_STRATEGY" in new
    assert "Measured timing regression" in new
    assert len(new) <= 2048
    audit = json.loads(
        (tmp_path / "a31cdb86bcca/reflections/campaign-xyz-physical.json").read_text()
    )
    assert audit["status"] == "REFLECTION_ACCEPTED"
    assert audit["inference"]["usage"]["total_tokens"] == 41
    assert "golden_rtl" not in audit
    assert chat.calls == 1


def test_truncation_falls_back_with_an_audit(tmp_path, monkeypatch):
    eval_path, _ = inputs(tmp_path, monkeypatch)
    new = ReflectiveLearner(config(), chat=FakeChat(finish="length")).refine(
        evaluation_path=eval_path,
        deterministic_feedback="Preserve the deterministic gate verdict.",
        output_dir=tmp_path,
        campaign_id="campaign-xyz",
        phase="local",
    )
    assert new == "Preserve the deterministic gate verdict."
    audit = json.loads((tmp_path / "a31cdb86bcca/reflections/campaign-xyz-local.json").read_text())
    assert audit["status"] == "FALLBACK_DETERMINISTIC"


def test_candidate_hash_mismatch_refuses_model_call(tmp_path, monkeypatch):
    eval_path, _ = inputs(tmp_path, monkeypatch)
    (tmp_path / "a31cdb86bcca/candidate.v").write_text("changed RTL")
    chat = FakeChat()
    with pytest.raises(reflection.ReflectionError, match="Candidate bytes changed"):
        ReflectiveLearner(config(), chat=chat).refine(
            evaluation_path=eval_path,
            deterministic_feedback="Verified data",
            output_dir=tmp_path,
            campaign_id="campaign-xyz",
            phase="local",
        )
    assert chat.calls == 0


def test_inference_failure_is_audited_and_deterministic_fallback(tmp_path, monkeypatch):
    eval_path, _ = inputs(tmp_path, monkeypatch)

    class FailingChat:
        def generate(self, **_):
            raise reflection.InferenceError("Mock provider unavailable")

    fallback = ReflectiveLearner(config(), chat=FailingChat()).refine(
        evaluation_path=eval_path,
        deterministic_feedback="Use verified gate evidence.",
        output_dir=tmp_path,
        campaign_id="campaign-xyz",
        phase="initial",
    )
    assert fallback == "Use verified gate evidence."
    audit = json.loads(
        (tmp_path / "a31cdb86bcca/reflections/campaign-xyz-initial.json").read_text()
    )
    assert audit["status"] == "FALLBACK_DETERMINISTIC"
    assert audit["failure_type"] == "InferenceError"


def test_failed_simulation_hashed_log_reaches_strategy_prompt(tmp_path, monkeypatch):
    eval_path, ev = inputs(tmp_path, monkeypatch)
    ev.overall_status = "REJECTED"
    ev.formal_equivalence.status = "NOT_RUN"
    ev.ppa_comparison = None
    log = tmp_path / "a31cdb86bcca/evaluations/f-eval/simulation_run.log"
    log.write_text("FSM_MISMATCH step=0 got=01/1 want=00/0\n")
    ev.stages["functional_simulation"] = NS(
        status="FAIL",
        reason=None,
        log=NS(path=str(log), sha256=hashlib.sha256(log.read_bytes()).hexdigest()),
    )

    class RecordingChat(FakeChat):
        def generate(self, **kwargs):
            self.user_prompt = kwargs["user_prompt"]
            return super().generate(**kwargs)

    chat = RecordingChat()
    ReflectiveLearner(config(), chat=chat).refine(
        evaluation_path=eval_path,
        deterministic_feedback="Simulation failed; preserve reference behavior.",
        output_dir=tmp_path,
        campaign_id="campaign-xyz",
        phase="local",
    )
    assert "FSM_MISMATCH step=0 got=01/1 want=00/0" in chat.user_prompt
    receipt = json.loads(
        (tmp_path / "a31cdb86bcca/reflections/campaign-xyz-local.json").read_text()
    )
    assert "FSM_MISMATCH" not in json.dumps(receipt)  # No raw failure logs persisted.
