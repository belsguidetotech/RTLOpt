"""Read verified Coordinator-attached Learner feedback for a later Designer run.

This is an optimization hint, NOT a substitute for independent EDA verification.
"""

import json
from pathlib import Path

from agents.candidate_handoff import build_evaluation_request
from agents.context import sha256_file
from agents.coordinator import CoordinatorError
from agents.schemas import DesignContext, EvaluationResult, LearningRecord


def load_attached_feedback(
    learning_path: str | Path, *, context: DesignContext, output_dir: str | Path
) -> str:
    """Require a same-design, hash-bound physical attachment ledger event."""
    root = Path(output_dir).resolve(strict=True)
    supplied = Path(learning_path)
    if supplied.is_symlink():
        raise CoordinatorError("Learner record cannot be a symlink")
    path = supplied.resolve(strict=True)
    if not path.is_file():
        raise CoordinatorError("Learner record must exist")
    record = LearningRecord.model_validate_json(path.read_text(encoding="utf-8"))
    candidate_root = (root / record.candidate_id).resolve()
    if candidate_root.parent != root:
        raise CoordinatorError("Learner record escapes campaign output directory")
    if path != candidate_root / "learning" / record.evaluation_id / "learning.json":
        raise CoordinatorError("Learner record is outside the expected attempt")
    evaluation_path = candidate_root / "evaluations" / record.evaluation_id / "evaluation.json"
    proposal_path = candidate_root / "proposal.json"
    evaluation = EvaluationResult.model_validate_json(evaluation_path.read_text(encoding="utf-8"))
    if evaluation.request.design_context != context:
        raise CoordinatorError("Learning refers to a different frozen design or baseline")
    request, checked_root = build_evaluation_request(
        proposal_path,
        context=context,
        policy=evaluation.request.policy,
        campaign_id=record.campaign_id,
        evaluation_id=record.evaluation_id,
    )
    if checked_root != candidate_root or request != evaluation.request:
        raise CoordinatorError("Learning refers to altered candidate or frozen inputs")
    if (
        record.candidate_id != evaluation.candidate_id
        or record.evaluation_status != evaluation.overall_status
        or record.formal_status != evaluation.formal_equivalence.status
        or record.stage_statuses
        != {name: stage.status for name, stage in evaluation.stages.items()}
        or record.proposal.sha256 != sha256_file(proposal_path)
        or record.evaluation.sha256 != sha256_file(evaluation_path)
    ):
        raise CoordinatorError("Learner record does not match its evaluation")
    ledger = root / f"{record.campaign_id}.jsonl"
    if ledger.is_symlink() or not ledger.is_file():
        raise CoordinatorError("Verified physical Coordinator ledger is missing")
    entry_matches = []
    for line in ledger.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        if (
            entry.get("event") == "PHYSICAL_EVALUATION_ATTACHED"
            and entry.get("evaluation_id") == record.evaluation_id
        ):
            entry_matches.append(entry)
    if len(entry_matches) != 1:
        raise CoordinatorError("Expected exactly one physical attachment event")
    entry = entry_matches[0]
    if (
        entry.get("candidate_id") != record.candidate_id
        or entry.get("campaign_id") != record.campaign_id
        or entry.get("learning") != {"path": str(path), "sha256": sha256_file(path)}
        or entry.get("evaluation")
        != {"path": str(evaluation_path), "sha256": sha256_file(evaluation_path)}
        or entry.get("proposal")
        != {"path": str(proposal_path), "sha256": sha256_file(proposal_path)}
    ):
        raise CoordinatorError("Coordinator ledger hashes differ from learning evidence")
    return record.feedback_for_designer
