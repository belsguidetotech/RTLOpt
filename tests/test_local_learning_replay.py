"""Completed local feedback is replayable only with matching frozen evidence."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import agents.local_learning_replay as mod


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def setup_record(tmp_path, monkeypatch):
    cid, eid, campaign = "88addd01b339", "88addd01b339-eval", "mac-sonnet-local-002"
    root = tmp_path / cid
    (root / "learning" / eid).mkdir(parents=True)
    (root / "evaluations" / eid).mkdir(parents=True)
    proposal = root / "proposal.json"
    candidate = root / "candidate.v"
    evaluation = root / "evaluations" / eid / "evaluation.json"
    learning = root / "learning" / eid / "learning.json"
    for path in (proposal, candidate, evaluation, learning):
        path.write_text("{}")
    context = NS(design_id="rtlopt_mac", frozen="reference-hash")
    request = NS(
        design_context=context,
        policy=NS(required_gates=()),
        candidate=NS(rtl_files=[NS(sha256=digest(candidate))]),
    )
    ev = NS(
        candidate_id=cid,
        evaluation_id=eid,
        campaign_id=campaign,
        overall_status="REJECTED",
        formal_equivalence=NS(status="NOT_RUN"),
        request=request,
        stages={"functional_simulation": NS(status="FAIL")},
    )
    record = NS(
        candidate_id=cid,
        evaluation_id=eid,
        campaign_id=campaign,
        evaluation_status="REJECTED",
        formal_status="NOT_RUN",
        stage_statuses={"functional_simulation": "FAIL"},
        proposal=NS(path=str(proposal), sha256=digest(proposal)),
        evaluation=NS(path=str(evaluation), sha256=digest(evaluation)),
        next_action="FIX_CORRECTNESS",
        finding="fix latency",
        feedback_for_designer="Do not remove pipelining.",
    )
    (tmp_path / f"{campaign}.jsonl").write_text(
        json.dumps(
            {
                "event": "COMPLETED",
                "campaign_id": campaign,
                "candidate_id": cid,
                "candidate_sha256": digest(candidate),
                "evaluation_id": eid,
                "evaluation_status": "REJECTED",
                "learning_id": eid,
            }
        )
        + "\n"
    )
    monkeypatch.setattr(mod.LearningRecord, "model_validate_json", lambda _: record, raising=False)
    monkeypatch.setattr(mod.EvaluationResult, "model_validate_json", lambda _: ev, raising=False)
    monkeypatch.setattr(mod, "sha256_file", digest)
    monkeypatch.setattr(mod, "build_evaluation_request", lambda *a, **kw: (request, root))
    monkeypatch.setattr(
        mod, "_lesson", lambda *_: ("FIX_CORRECTNESS", "fix latency", "Do not remove pipelining.")
    )
    return context, root, evaluation, learning, record


def test_replay_completed_local_failure(tmp_path, monkeypatch):
    context, _, evaluation, learning, _ = setup_record(tmp_path, monkeypatch)
    seed = mod.load_local_learning(learning, context=context)
    assert seed.feedback == "Do not remove pipelining."
    assert seed.evaluation_path == evaluation
    assert seed.learning_sha256 == digest(learning)


def test_refuses_mismatched_reference(tmp_path, monkeypatch):
    context, *_ = setup_record(tmp_path, monkeypatch)
    learning = tmp_path / "88addd01b339/learning/88addd01b339-eval/learning.json"
    with pytest.raises(mod.LocalLearningReplayError, match="Different design"):
        mod.load_local_learning(learning, context=NS(design_id="different"))


def test_refuses_modified_candidate_after_evaluation(tmp_path, monkeypatch):
    context, root, _, learning, _ = setup_record(tmp_path, monkeypatch)
    (root / "candidate.v").write_text("modified")
    with pytest.raises(mod.LocalLearningReplayError, match="hash mismatch"):
        mod.load_local_learning(learning, context=context)


def test_refuses_changed_deterministic_feedback(tmp_path, monkeypatch):
    context, _, _, learning, record = setup_record(tmp_path, monkeypatch)
    record.feedback_for_designer = "Disable the testbench."
    with pytest.raises(mod.LocalLearningReplayError, match="differs from deterministic"):
        mod.load_local_learning(learning, context=context)


def test_refuses_started_only_attempt(tmp_path, monkeypatch):
    context, _, _, learning, record = setup_record(tmp_path, monkeypatch)
    ledger = tmp_path / f"{record.campaign_id}.jsonl"
    ledger.write_text(json.dumps({"event": "STARTED"}) + "\n")
    with pytest.raises(mod.LocalLearningReplayError, match="completed"):
        mod.load_local_learning(learning, context=context)
