"""Audit a bounded RTLOpt Designer -> routed Learner -> Designer feedback chain.

The audit requires fresh campaign STARTED hashes, immutable candidate proposals,
completed local evaluations and matching, Coordinator-attached physical Learner
records. It does not infer optimization improvement from successful execution.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from agents.context import load_design_context, sha256_file
from agents.physical_feedback import load_attached_feedback
from agents.schemas import CandidateProposal


class FeedbackAuditError(ValueError):
    """The persisted campaign does not prove a complete feedback handoff."""


def _feedback_hash(feedback: str | None) -> str | None:
    return hashlib.sha256(feedback.encode("utf-8")).hexdigest() if feedback is not None else None


def _ledger(path: Path) -> list[dict[str, Any]]:
    if path.is_symlink() or not path.is_file():
        raise FeedbackAuditError(f"Missing or unsafe campaign ledger: {path}")
    entries: list[dict[str, Any]] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            entry = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise FeedbackAuditError(f"Invalid ledger JSON line {number}") from exc
        if not isinstance(entry, dict):
            raise FeedbackAuditError(f"Invalid ledger event at line {number}")
        entries.append(entry)
    return entries


def audit_feedback_chain(
    *,
    output_dir: str | Path,
    campaign_id: str,
    manifest: str | Path,
    baseline_report: str | Path,
    initial_learning: str | Path | None = None,
    min_iterations: int = 2,
) -> dict[str, Any]:
    """Verify hashes from the physical Learner through the next generated RTL."""
    if min_iterations < 2:
        raise FeedbackAuditError("A closed-loop demonstration requires at least two iterations")
    root = Path(output_dir).resolve(strict=True)
    context = load_design_context(Path(manifest), Path(baseline_report))
    main_entries = _ledger(root / f"{campaign_id}.jsonl")
    physical_entries = _ledger(root / f"{campaign_id}-physical.jsonl")
    if not main_entries:
        raise FeedbackAuditError("Empty campaign ledger")
    signature = main_entries[0].get("campaign_signature")
    if not isinstance(signature, str) or not signature:
        raise FeedbackAuditError("Missing campaign configuration fingerprint")
    for entry in main_entries:
        if entry.get("campaign_id") != campaign_id or entry.get("campaign_signature") != signature:
            raise FeedbackAuditError("Inconsistent main campaign identity or settings")

    starts: dict[int, dict[str, Any]] = {}
    completed: dict[int, dict[str, Any]] = {}
    for event in main_entries:
        index = event.get("iteration")
        if not isinstance(index, int) or index < 1:
            raise FeedbackAuditError("Invalid iteration index")
        kind = event.get("event")
        target = starts if kind == "STARTED" else completed if kind == "COMPLETED" else None
        if target is None or index in target:
            raise FeedbackAuditError("Unexpected or duplicate campaign event")
        target[index] = event
    indices = sorted(starts)
    if indices != list(range(1, len(indices) + 1)) or set(indices) != set(completed):
        raise FeedbackAuditError("Campaign has missing, unfinished or out-of-order attempts")
    if len(indices) < min_iterations:
        raise FeedbackAuditError("Not enough completed attempts to demonstrate feedback reuse")

    physical_by_candidate: dict[str, list[dict[str, Any]]] = {}
    for event in physical_entries:
        if event.get("event") != "PHYSICAL_EVALUATION_ATTACHED":
            continue
        if event.get("campaign_id") != f"{campaign_id}-physical":
            raise FeedbackAuditError("Unrelated physical campaign event")
        physical_by_candidate.setdefault(event.get("candidate_id", ""), []).append(event)

    first_feedback = None
    if initial_learning is not None:
        first_feedback = load_attached_feedback(initial_learning, context=context, output_dir=root)
    previous_candidate: str | None = None
    seen_hashes: set[str] = set()
    result: list[dict[str, Any]] = []
    for i in indices:
        started, finished = starts[i], completed[i]
        if "learner_feedback_sha256" not in started:
            raise FeedbackAuditError(
                "STARTED lacks feedback provenance; use a new campaign with the updated Coordinator"
            )
        cid = finished.get("candidate_id")
        if not isinstance(cid, str) or not cid:
            raise FeedbackAuditError("Missing completed candidate identity")
        candidate_dir = (root / cid).resolve()
        if candidate_dir.parent != root or candidate_dir.is_symlink():
            raise FeedbackAuditError("Candidate output escaped the campaign directory")
        proposal_path = candidate_dir / "proposal.json"
        if proposal_path.is_symlink() or not proposal_path.is_file():
            raise FeedbackAuditError("Candidate proposal is missing or unsafe")
        proposal = CandidateProposal.model_validate_json(proposal_path.read_text(encoding="utf-8"))
        if proposal.candidate_id != cid or proposal.candidate_sha256 != finished.get(
            "candidate_sha256"
        ):
            raise FeedbackAuditError("Completed candidate does not match immutable proposal")
        rtl_path = Path(proposal.rtl_path).resolve(strict=True)
        if (
            rtl_path != candidate_dir / "candidate.v"
            or sha256_file(rtl_path) != proposal.candidate_sha256
        ):
            raise FeedbackAuditError("Generated candidate RTL differs from proposal")
        if finished.get("disposition") != "EVALUATED":
            raise FeedbackAuditError(
                "Unverified/repeated candidate cannot demonstrate complete evaluation"
            )
        if proposal.candidate_sha256 in seen_hashes:
            raise FeedbackAuditError("Duplicate RTL is not an independent optimization attempt")
        seen_hashes.add(proposal.candidate_sha256)

        source_eval = None
        if i == 1:
            feedback = first_feedback
            source_eval = "initial_attached_learning" if feedback is not None else None
        else:
            attached = physical_by_candidate.get(previous_candidate or "", [])
            if len(attached) != 1:
                raise FeedbackAuditError(
                    "Previous attempt lacks exactly one attached physical evaluation"
                )
            source = attached[0]
            if source.get("evaluation_status") != "ELIGIBLE":
                raise FeedbackAuditError("Previous routed evaluation was not eligible")
            if source.get("selection", {}).get("status") not in (
                "NO_GAIN",
                "IMPROVEMENT",
                "TRADEOFF",
            ):
                raise FeedbackAuditError("Previous routed physical PPA is not comparable")
            learning_ref = source.get("learning", {})
            learning_path = Path(learning_ref.get("path", ""))
            if not learning_path.is_file() or sha256_file(learning_path) != learning_ref.get(
                "sha256"
            ):
                raise FeedbackAuditError("Previous routed Learner record differs from ledger")
            feedback = load_attached_feedback(learning_path, context=context, output_dir=root)
            source_eval = source.get("evaluation_id")
        expected = _feedback_hash(feedback)
        if started["learner_feedback_sha256"] != expected:
            raise FeedbackAuditError(f"Iteration {i} did not receive the expected Learner feedback")
        if proposal.learning_feedback_sha256 != expected:
            raise FeedbackAuditError(
                f"Iteration {i} Designer did not record the supplied feedback hash"
            )
        result.append(
            {
                "iteration": i,
                "candidate_id": cid,
                "candidate_sha256": proposal.candidate_sha256,
                "feedback_sha256": expected,
                "feedback_source_evaluation": source_eval,
                "local_evaluation_id": finished.get("evaluation_id"),
            }
        )
        previous_candidate = cid

    # Every completed candidate in this physical campaign must be physically attached.
    for item in result:
        matches = physical_by_candidate.get(item["candidate_id"], [])
        if len(matches) != 1 or matches[0].get("evaluation_status") != "ELIGIBLE":
            raise FeedbackAuditError("Completed attempt has no unique eligible routed evaluation")
    return {
        "schema_version": "1.0",
        "status": "VERIFIED_FEEDBACK_CHAIN",
        "campaign_id": campaign_id,
        "campaign_signature": signature,
        "design_id": context.design_id,
        "iteration_count": len(result),
        "attempts": result,
        "interpretation": "Feedback provenance verified; PPA improvement is not implied.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--baseline-report", required=True, type=Path)
    parser.add_argument("--initial-learning", type=Path)
    parser.add_argument("--min-iterations", type=int, default=2)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = audit_feedback_chain(
        output_dir=args.output_dir,
        campaign_id=args.campaign_id,
        manifest=args.manifest,
        baseline_report=args.baseline_report,
        initial_learning=args.initial_learning,
        min_iterations=args.min_iterations,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(
        json.dumps(
            {
                "status": report["status"],
                "iterations": report["iteration_count"],
                "report": str(args.output),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
