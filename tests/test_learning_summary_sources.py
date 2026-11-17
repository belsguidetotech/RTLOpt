"""Tests for generic local/physical Learner input selection (no paid calls)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from research import run_learning_summary as runner

CID = "2c6c5b06ade8"


def make_learning(root: Path, eid: str, *, recorded: str) -> Path:
    path = root / CID / "learning" / eid / "learning.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"recorded_at_utc": recorded}))
    return path


def write_event(root: Path, campaign: str, *, kind: str, eid: str) -> None:
    event = {
        "event": "PHYSICAL_EVALUATION_ATTACHED" if kind == "physical" else "COMPLETED",
        "candidate_id": CID,
        "evaluation_id": eid,
        "campaign_id": campaign,
        "disposition": "EVALUATED",
    }
    with (root / f"{campaign}.jsonl").open("a") as fp:
        fp.write(json.dumps(event) + "\n")


def test_latest_physical_selects_attached_record_by_timestamp(tmp_path):
    older = make_learning(tmp_path, "ppa-101", recorded="2026-11-15T12:00:00+00:00")
    newer = make_learning(tmp_path, "ppa-102", recorded="2026-11-16T14:00:00+00:00")
    make_learning(tmp_path, "local-103", recorded="2026-11-17T14:00:00+00:00")
    write_event(tmp_path, "first", kind="physical", eid="ppa-101")
    write_event(tmp_path, "second", kind="physical", eid="ppa-102")
    write_event(tmp_path, "third", kind="local", eid="local-103")
    assert runner.find_latest_learning(tmp_path, kind="physical") == newer
    assert (
        runner.find_latest_learning(tmp_path, kind="local")
        == tmp_path / CID / "learning" / "local-103" / "learning.json"
    )
    assert older != newer


def test_latest_physical_requires_attached_event(tmp_path):
    make_learning(tmp_path, "ppa-999", recorded="2026-11-16T14:00:00+00:00")
    with pytest.raises(runner.LearningSummaryInputError, match="No physical learning"):
        runner.find_latest_learning(tmp_path, kind="physical")


def test_filter_candidate_rejects_invalid_id(tmp_path):
    with pytest.raises(runner.LearningSummaryInputError, match="candidate-id"):
        runner.find_latest_learning(tmp_path, kind="physical", candidate_id="../outside")


def test_physical_goes_to_attached_loader_not_local(tmp_path, monkeypatch):
    record_path = make_learning(tmp_path, "ppa-234", recorded="2026-11-16T14:00:00+00:00")
    eval_file = tmp_path / CID / "evaluations" / "ppa-234" / "evaluation.json"
    eval_file.parent.mkdir(parents=True)
    eval_file.write_text("{}")
    ctx = object()
    ev = NS(
        overall_status="ELIGIBLE",
        stages={"physical_ppa": NS(status="PASS")},
        request=NS(design_context=ctx),
        formal_equivalence=NS(status="PROVED"),
    )
    record = NS(candidate_id=CID, evaluation_id="ppa-234")
    monkeypatch.setattr(runner.LearningRecord, "model_validate_json", lambda _: record)
    monkeypatch.setattr(runner.EvaluationResult, "model_validate_json", lambda _: ev)

    def unexpected(*_args, **_kwargs):
        raise AssertionError("Local-only loader must not run on physical evidence")

    monkeypatch.setattr(runner, "load_local_learning", unexpected)
    calls = []

    def physical_loader(path, *, context, output_dir):
        calls.append((path, context, output_dir))
        return "Measured PPA gain; verify and measure future variants."

    monkeypatch.setattr(runner, "load_attached_feedback", physical_loader)
    source = runner.load_reflection_source(record_path)
    assert source.kind == "PHYSICAL_ATTACHED"
    assert source.deterministic_feedback.startswith("Measured PPA")
    assert calls == [(record_path, ctx, tmp_path)]


def test_local_goes_to_local_loader(tmp_path, monkeypatch):
    record_path = make_learning(tmp_path, "local-234", recorded="2026-11-16T14:00:00+00:00")
    eval_file = tmp_path / CID / "evaluations" / "local-234" / "evaluation.json"
    eval_file.parent.mkdir(parents=True)
    eval_file.write_text("{}")
    ctx = object()
    ev = NS(
        overall_status="VERIFIED",
        stages={"compilation": NS(status="PASS")},
        request=NS(design_context=ctx),
        formal_equivalence=NS(status="PROVED"),
    )
    record = NS(candidate_id=CID, evaluation_id="local-234")
    monkeypatch.setattr(runner.LearningRecord, "model_validate_json", lambda _: record)
    monkeypatch.setattr(runner.EvaluationResult, "model_validate_json", lambda _: ev)

    def unexpected(*_args, **_kwargs):
        raise AssertionError("Physical loader must not run on local evidence")

    monkeypatch.setattr(runner, "load_attached_feedback", unexpected)
    monkeypatch.setattr(
        runner,
        "load_local_learning",
        lambda path, *, context: NS(
            evaluation_path=eval_file,
            source_root=tmp_path,
            feedback="Local correctness verified; PPA not measured.",
        ),
    )
    source = runner.load_reflection_source(record_path)
    assert source.kind == "LOCAL_COMPLETED"
    assert source.evaluation_path == eval_file


def test_missing_evidence_does_not_call_model(tmp_path, monkeypatch):
    monkeypatch.setattr(
        runner.ReflectiveLearner,
        "refine",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("Unexpected inference")),
    )
    with pytest.raises(SystemExit) as exc:
        runner.main(["--latest-physical", str(tmp_path), "--execute"])
    assert exc.value.code == 2
