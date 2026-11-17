"""Generic, success/failure Learner summaries with deterministic fallback."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import agents.reflective_learner as module
from agents.reflective_learner import ReflectiveConfig, ReflectiveLearner, _parse_summary


def cfg():
    return ReflectiveConfig(
        model="research/reasoner",
        base_url="https://localhost.example/v1",
        provider=None,
        seed=11,
        max_tokens=1024,
    )


def fixture(tmp_path: Path, monkeypatch, *, status="REJECTED"):
    candidate_id = "88addd01b339"
    root = tmp_path / candidate_id
    root.mkdir()
    candidate = root / "candidate.v"
    candidate.write_text("module mac; wire product; endmodule\n")
    golden = tmp_path / "golden.v"
    golden.write_text("module mac; reg product_reg; endmodule\n")
    prop = root / "proposal.json"
    prop.write_text(
        json.dumps(
            {
                "candidate_id": candidate_id,
                "candidate_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
                "hypothesis": "Remove a register to save area.",
                "preflight_status": "PASS",
                "status": "GENERATED_NOT_VERIFIED",
            }
        )
    )
    eval_file = root / "evaluations" / "eval-1" / "evaluation.json"
    eval_file.parent.mkdir(parents=True)
    eval_file.write_text("{}")

    def ref(path):
        return NS(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    log = eval_file.parent / "simulation.log"
    log.write_text("MAC_MISMATCH cycle=12 got=-6900 want=0\n")
    stages = {
        "compilation": NS(status="PASS", reason=None, log=None),
        "functional_simulation": NS(
            status="FAIL" if status == "REJECTED" else "PASS",
            reason=None,
            log=ref(log) if status == "REJECTED" else None,
        ),
        "generic_synthesis": NS(
            status="NOT_RUN" if status == "REJECTED" else "PASS",
            reason=None,
            log=None,
        ),
    }
    ev = NS(
        candidate_id=candidate_id,
        evaluation_id="eval-1",
        overall_status=status,
        formal_equivalence=NS(status="NOT_RUN" if status == "REJECTED" else "PROVED"),
        stages=stages,
        ppa_comparison=None,
        request=NS(
            candidate=NS(rtl_files=[ref(candidate)], proposal=ref(prop)),
            design_context=NS(top_module="mac", golden_rtl_files=[ref(golden)]),
        ),
    )
    monkeypatch.setattr(module.EvaluationResult, "model_validate_json", lambda _: ev, raising=False)
    monkeypatch.setattr(
        module, "sha256_file", lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
    )
    return root, eval_file, ev, log


def make_chat(reply):
    class Chat:
        def __init__(self):
            self.calls = []

        def generate(self, **kwargs):
            self.calls.append(kwargs)
            return reply, "stop", {"usage": {"completion_tokens": 123}}

    return Chat()


def run(tmp_path, eval_file, chat):
    return ReflectiveLearner(cfg(), chat=chat).refine(
        evaluation_path=eval_file,
        deterministic_feedback="Correctness failed.",
        output_dir=tmp_path,
        campaign_id="research-learner",
        phase="local",
    )


def test_failed_run_receives_proposal_and_hashed_failure_log(tmp_path, monkeypatch):
    root, evaluation, _, _ = fixture(tmp_path, monkeypatch)
    chat = make_chat(
        json.dumps(
            {
                "diagnosis": "The output differs at cycle twelve because a pipeline stage moved.",
                "lesson": "Preserve cycle-accurate register latency when optimizing pipelined RTL.",
                "next_transformation": "Restore the product register and optimize combinational multiplication.",
                "risk": "The resulting MAC may still be slower after routing and requires formal proof.",
                "extraneous": "untrusted",
            }
        )
    )
    feedback = run(tmp_path, evaluation, chat)
    assert "UNVERIFIED_REFLECTIVE_STRATEGY" in feedback
    sent = json.loads(chat.calls[0]["user_prompt"])
    assert (
        "MAC_MISMATCH cycle=12"
        in sent["failure_evidence"]["functional_simulation"]["hashed_log_excerpt"]
    )
    assert sent["designer_attempt"]["hypothesis_unverified"] == "Remove a register to save area."
    receipt = json.loads((root / "reflections/research-learner-local.json").read_text())
    assert receipt["status"] == "REFLECTION_ACCEPTED"
    assert receipt["learning_summary"]["observed_verdict"] == "REJECTED"
    assert receipt["learning_summary"]["lesson_unverified"].startswith("Preserve cycle")
    assert receipt["validation_diagnostics"]["ignored_extra_field_count"] == 1
    assert "golden_rtl" not in json.dumps(receipt)
    assert "MAC_MISMATCH" not in json.dumps(receipt)


def test_successful_local_run_creates_summary_without_claiming_ppa(tmp_path, monkeypatch):
    root, evaluation, _, _ = fixture(tmp_path, monkeypatch, status="VERIFIED")
    chat = make_chat(
        json.dumps(
            {
                "diagnosis": "Compilation simulation and formal equivalence passed, but no routed PPA was measured.",
                "lesson": "Equivalent RTL variants need separate physical measurements to show gain.",
                "next_transformation": "Try optimizing the signed multiplier's combinational architecture.",
                "risk": "A new multiplier can fail formal equivalence due to sign extension.",
            }
        )
    )
    run(tmp_path, evaluation, chat)
    report = json.loads((root / "reflections/research-learner-local.json").read_text())
    assert report["outcome_evidence"]["verdict"] == "VERIFIED"
    assert report["outcome_evidence"]["formal_status"] == "PROVED"
    assert report["status"] == "REFLECTION_ACCEPTED"
    assert report["learning_summary"]["model_summary_unverified"].startswith("Compilation")


def test_json_fence_and_legacy_three_fields_are_accepted():
    result, diag = _parse_summary("""```json
{"diagnosis":"The run failed on simulation.","next_transformation":"Keep registered product latency intact.","risk":"Check EQY and timing after changes."}
```""")
    assert result["lesson"] == result["diagnosis"]
    assert diag["normalized_json_fence"] is True


def test_invalid_json_keeps_deterministic_fallback_with_code(tmp_path, monkeypatch):
    root, evaluation, _, _ = fixture(tmp_path, monkeypatch)
    chat = make_chat("Here is an explanation, not JSON.")
    assert run(tmp_path, evaluation, chat) == "Correctness failed."
    receipt = json.loads((root / "reflections/research-learner-local.json").read_text())
    assert receipt["status"] == "FALLBACK_DETERMINISTIC"
    assert receipt["failure_code"] == "INVALID_JSON"


def test_tampered_log_prevents_llm_inference(tmp_path, monkeypatch):
    _, evaluation, _, log = fixture(tmp_path, monkeypatch)
    log.write_text("changed diagnostic")
    chat = make_chat("{}")
    with pytest.raises(module.ReflectionError, match="evidence log invalid"):
        run(tmp_path, evaluation, chat)
    assert chat.calls == []


def test_tampered_proposal_prevents_llm_inference(tmp_path, monkeypatch):
    root, evaluation, _, _ = fixture(tmp_path, monkeypatch)
    (root / "proposal.json").write_text("{}")
    chat = make_chat("{}")
    with pytest.raises(module.ReflectionError, match="proposal changed"):
        run(tmp_path, evaluation, chat)
    assert chat.calls == []
