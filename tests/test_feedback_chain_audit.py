"""Adversarial checks for the persisted routed-feedback provenance chain."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agents.schemas import CandidateProposal
from research import audit_feedback_chain as mod


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build(tmp_path: Path, monkeypatch):
    root = tmp_path / "experiments"
    root.mkdir()
    campaign = "two-iteration-001"
    feedback1 = "prior validated physical feedback"
    feedback2 = "routed PPA has no gain; try a structural optimization"
    # Mock only the already separately tested physical-evidence loader; this
    # test exercises provenance linkage and the immutable ledger structure.
    monkeypatch.setattr(
        mod, "load_design_context", lambda *a: SimpleNamespace(design_id="counter_12")
    )
    monkeypatch.setattr(
        mod,
        "load_attached_feedback",
        lambda path, **kw: json.loads(Path(path).read_text())["feedback_for_designer"],
    )
    initial = root / "initial.json"
    initial.write_text(json.dumps({"feedback_for_designer": feedback1}))
    main, physical = [], []
    for i, (cid, feedback) in enumerate(
        (("aaaaaaaaaaaa", feedback1), ("bbbbbbbbbbbb", feedback2)), 1
    ):
        candidate_dir = root / cid
        candidate_dir.mkdir()
        rtl = candidate_dir / "candidate.v"
        rtl.write_text(f"module verified_counter_12; wire x{i}; endmodule\n")
        candidate_hash = sha(rtl.read_bytes())
        proposal = CandidateProposal(
            candidate_id=cid,
            model="mock",
            reference_module="verified_counter_12",
            reference_rtl="golden.v",
            spec_path="spec.txt",
            baseline_report="baseline.json",
            rtl_path=str(rtl),
            hypothesis="try another structure",
            parent_sha256="1" * 64,
            spec_sha256="2" * 64,
            baseline_report_sha256="3" * 64,
            candidate_sha256=candidate_hash,
            learning_feedback_sha256=sha(feedback.encode()),
            finish_reason="stop",
            repair_count=0,
            preflight_status="PASS",
            preflight_error=None,
            validation_errors=[],
            status="GENERATED_PREFLIGHT_PASSED",
        )
        (candidate_dir / "proposal.json").write_text(proposal.model_dump_json())
        main.extend(
            (
                {
                    "campaign_id": campaign,
                    "campaign_signature": "sig",
                    "iteration": i,
                    "event": "STARTED",
                    "learner_feedback_sha256": sha(feedback.encode()),
                },
                {
                    "campaign_id": campaign,
                    "campaign_signature": "sig",
                    "iteration": i,
                    "event": "COMPLETED",
                    "candidate_id": cid,
                    "candidate_sha256": candidate_hash,
                    "evaluation_id": f"local{i}",
                    "disposition": "EVALUATED",
                },
            )
        )
        learning = candidate_dir / "physical_learning.json"
        learning.write_text(json.dumps({"feedback_for_designer": feedback2}))
        physical.append(
            {
                "campaign_id": f"{campaign}-physical",
                "event": "PHYSICAL_EVALUATION_ATTACHED",
                "candidate_id": cid,
                "evaluation_status": "ELIGIBLE",
                "evaluation_id": f"physical{i}",
                "selection": {"status": "NO_GAIN"},
                "learning": {"path": str(learning), "sha256": sha(learning.read_bytes())},
            }
        )
    main_path = root / f"{campaign}.jsonl"
    phys_path = root / f"{campaign}-physical.jsonl"
    main_path.write_text("\n".join(json.dumps(x) for x in main) + "\n")
    phys_path.write_text("\n".join(json.dumps(x) for x in physical) + "\n")
    kwargs = {
        "output_dir": root,
        "campaign_id": campaign,
        "manifest": tmp_path / "unused.toml",
        "baseline_report": tmp_path / "unused.json",
        "initial_learning": initial,
    }
    return kwargs, main_path, phys_path, root


def test_audit_two_realized_feedback_links(tmp_path, monkeypatch):
    kwargs, _, _, _ = build(tmp_path, monkeypatch)
    result = mod.audit_feedback_chain(**kwargs)
    assert result["status"] == "VERIFIED_FEEDBACK_CHAIN"
    assert result["iteration_count"] == 2
    assert result["attempts"][1]["feedback_source_evaluation"] == "physical1"
    assert result["attempts"][1]["feedback_sha256"] == sha(
        b"routed PPA has no gain; try a structural optimization"
    )


def test_audit_rejects_wrong_second_proposal_feedback(tmp_path, monkeypatch):
    kwargs, _, _, root = build(tmp_path, monkeypatch)
    p = root / "bbbbbbbbbbbb" / "proposal.json"
    proposal = json.loads(p.read_text())
    proposal["learning_feedback_sha256"] = "0" * 64
    p.write_text(json.dumps(proposal))
    with pytest.raises(mod.FeedbackAuditError, match="Designer did not record"):
        mod.audit_feedback_chain(**kwargs)


def test_audit_rejects_tampered_learner_file(tmp_path, monkeypatch):
    kwargs, _, _, root = build(tmp_path, monkeypatch)
    path = root / "aaaaaaaaaaaa" / "physical_learning.json"
    path.write_text(json.dumps({"feedback_for_designer": "tampered"}))
    with pytest.raises(mod.FeedbackAuditError, match="differs from ledger"):
        mod.audit_feedback_chain(**kwargs)


def test_audit_rejects_missing_provenance_start(tmp_path, monkeypatch):
    kwargs, ledger, _, _ = build(tmp_path, monkeypatch)
    rows = [json.loads(x) for x in ledger.read_text().splitlines()]
    rows[1].pop("learner_feedback_sha256", None)
    rows[2].pop("learner_feedback_sha256")
    ledger.write_text("\n".join(json.dumps(x) for x in rows) + "\n")
    with pytest.raises(mod.FeedbackAuditError, match="STARTED lacks"):
        mod.audit_feedback_chain(**kwargs)


def test_audit_rejects_incomplete_physical_attachment(tmp_path, monkeypatch):
    kwargs, _, ledger, _ = build(tmp_path, monkeypatch)
    rows = [json.loads(x) for x in ledger.read_text().splitlines()]
    rows[0]["evaluation_status"] = "UNVERIFIED"
    ledger.write_text("\n".join(json.dumps(x) for x in rows) + "\n")
    with pytest.raises(mod.FeedbackAuditError, match="not eligible"):
        mod.audit_feedback_chain(**kwargs)


def test_audit_requires_two_completed_iterations(tmp_path, monkeypatch):
    kwargs, ledger, _, _ = build(tmp_path, monkeypatch)
    rows = [json.loads(x) for x in ledger.read_text().splitlines()]
    ledger.write_text("\n".join(json.dumps(x) for x in rows[:2]) + "\n")
    with pytest.raises(mod.FeedbackAuditError, match="Not enough"):
        mod.audit_feedback_chain(**kwargs)
