"""Hash-checked replay of a completed *local* Learner record.

Provides an explicit non-blinded start for a subsequent RTL campaign. This does
not make an unverified RTL candidate eligible for physical PPA.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from agents.candidate_handoff import build_evaluation_request
from agents.context import sha256_file
from agents.learning_engine import _lesson
from agents.schemas import DesignContext, EvaluationResult, LearningRecord


class LocalLearningReplayError(ValueError):
    pass


@dataclass(frozen=True)
class LocalLearningSeed:
    feedback: str
    learning_path: Path
    evaluation_path: Path
    source_root: Path
    candidate_id: str
    learning_sha256: str
    evaluation_sha256: str


def load_local_learning(learning_path: str | Path, *, context: DesignContext) -> LocalLearningSeed:
    """Validate exact proposal/evaluation/learning and completed ledger provenance.

    Rejects physical-attachment records, uncompleted attempts, mutated file
    contents and attempts from other frozen design contexts. Not a signature:
    an adversary able to rewrite all files can rewrite their hashes too.
    """
    supplied = Path(learning_path)
    if supplied.is_symlink() or not supplied.is_file():
        raise LocalLearningReplayError("Missing or symlinked local learning record")
    path = supplied.resolve(strict=True)
    try:
        record = LearningRecord.model_validate_json(path.read_text(encoding="utf-8"))
        candidate_root = path.parents[2]
        source_root = path.parents[3]
        if candidate_root.is_symlink() or source_root.is_symlink():
            raise LocalLearningReplayError("Symlinked learning directory refused")
        if (
            candidate_root.name != record.candidate_id
            or path != candidate_root / "learning" / record.evaluation_id / "learning.json"
        ):
            raise LocalLearningReplayError("Learning record is not in its candidate directory")
        evaluation_path = candidate_root / "evaluations" / record.evaluation_id / "evaluation.json"
        proposal_path = candidate_root / "proposal.json"
        candidate_path = candidate_root / "candidate.v"
        for file in (evaluation_path, proposal_path, candidate_path):
            if file.is_symlink() or not file.is_file():
                raise LocalLearningReplayError("Missing or symlinked source evidence")
        evaluation = EvaluationResult.model_validate_json(
            evaluation_path.read_text(encoding="utf-8")
        )
        if evaluation.request.design_context != context:
            raise LocalLearningReplayError("Different design context or baseline")
        if evaluation.overall_status not in {
            "REJECTED",
            "VERIFIED",
            "UNVERIFIED",
            "ERROR",
            "INCOMPLETE",
        }:
            raise LocalLearningReplayError("Not a local evaluation record")
        request, checked_root = build_evaluation_request(
            proposal_path,
            context=context,
            policy=evaluation.request.policy,
            campaign_id=record.campaign_id,
            evaluation_id=record.evaluation_id,
        )
        if request != evaluation.request or checked_root != candidate_root:
            raise LocalLearningReplayError("Reconstructed request does not match evaluation")
        if (
            evaluation.candidate_id != record.candidate_id
            or evaluation.evaluation_id != record.evaluation_id
            or evaluation.campaign_id != record.campaign_id
            or record.evaluation_status != evaluation.overall_status
            or record.formal_status != evaluation.formal_equivalence.status
            or record.stage_statuses
            != {name: stage.status for name, stage in evaluation.stages.items()}
            or record.proposal.sha256 != sha256_file(proposal_path)
            or Path(record.proposal.path).resolve() != proposal_path
            or record.evaluation.sha256 != sha256_file(evaluation_path)
            or Path(record.evaluation.path).resolve() != evaluation_path
            or evaluation.request.candidate.rtl_files[0].sha256 != sha256_file(candidate_path)
        ):
            raise LocalLearningReplayError(
                "Local learning record/evaluation/proposal hash mismatch"
            )
        # Recompute the deterministic, local-only learning recommendation to
        # guard against a modified feedback string in learning.json.
        action, finding, feedback = _lesson(evaluation)
        if (
            record.next_action != action
            or record.finding != finding
            or record.feedback_for_designer != feedback
        ):
            raise LocalLearningReplayError("Learning feedback differs from deterministic evidence")
        # Require one corresponding completed Coordinator event. It cannot be
        # from a STARTED-only generation that crashed or an attached physical run.
        ledger = source_root / f"{record.campaign_id}.jsonl"
        if ledger.is_symlink() or not ledger.is_file():
            raise LocalLearningReplayError("Missing or symlinked campaign ledger")
        events = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
        matching = [
            item
            for item in events
            if item.get("event") == "COMPLETED"
            and item.get("candidate_id") == record.candidate_id
            and item.get("evaluation_id") == record.evaluation_id
        ]
        if len(matching) != 1:
            raise LocalLearningReplayError("Expected exactly one completed evaluated attempt")
        completed = matching[0]
        if (
            completed.get("campaign_id") != record.campaign_id
            or completed.get("candidate_sha256") != sha256_file(candidate_path)
            or completed.get("evaluation_status") != evaluation.overall_status
            or completed.get("learning_id") != record.evaluation_id
        ):
            raise LocalLearningReplayError("Coordinator ledger does not match learning evidence")
        return LocalLearningSeed(
            feedback=feedback,
            learning_path=path,
            evaluation_path=evaluation_path,
            source_root=source_root,
            candidate_id=record.candidate_id,
            learning_sha256=sha256_file(path),
            evaluation_sha256=sha256_file(evaluation_path),
        )
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        if isinstance(exc, LocalLearningReplayError):
            raise
        raise LocalLearningReplayError(
            f"Cannot verify local learning evidence: {type(exc).__name__}"
        ) from exc
