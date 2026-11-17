"""Evidence-grounded LLM reflection on LOCAL or PHYSICAL RTL evaluations.

Exact record (automatically chooses the correct validator):
    python -m research.run_learning_summary --learning-record PATH

Discover latest physically attached evaluation, without copying nested paths:
    python -m research.run_learning_summary --latest-physical CAMPAIGN_DIR

Discover latest local completed evaluation:
    python -m research.run_learning_summary --latest-local CAMPAIGN_DIR

Append --execute to authorize one paid LLM call. All modes are read-only except
for the new, immutable reflection receipt. Formal/PPA truth remains with EDA.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from agents.local_learning_replay import load_local_learning
from agents.physical_feedback import load_attached_feedback
from agents.reflective_learner import ReflectiveConfig, ReflectiveLearner
from agents.schemas import EvaluationResult, LearningRecord


class LearningSummaryInputError(ValueError):
    """Unsupported, ambiguous, or unverifiable learning evidence."""


@dataclass(frozen=True)
class ReflectionSource:
    kind: str
    learning_path: Path
    evaluation_path: Path
    source_root: Path
    candidate_id: str
    deterministic_feedback: str
    evaluation: EvaluationResult


def _candidate_pattern(candidate_id: str | None) -> None:
    if candidate_id is not None and not re.fullmatch(r"[0-9a-f]{12}", candidate_id):
        raise LearningSummaryInputError(
            "--candidate-id must be 12 lowercase hexadecimal characters"
        )


def _recorded_at(record_path: Path) -> datetime:
    if record_path.is_symlink() or not record_path.is_file():
        raise LearningSummaryInputError(f"Missing or symlinked learning record: {record_path}")
    try:
        recorded = json.loads(record_path.read_text(encoding="utf-8"))["recorded_at_utc"]
        moment = datetime.fromisoformat(recorded.replace("Z", "+00:00"))
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        raise LearningSummaryInputError(f"Invalid learning timestamp: {record_path}") from exc
    if moment.tzinfo is None:
        raise LearningSummaryInputError(f"Learning timestamp must have a timezone: {record_path}")
    return moment.astimezone(timezone.utc)


def find_latest_learning(
    campaign_dir: str | Path,
    *,
    kind: str,
    candidate_id: str | None = None,
) -> Path:
    """Discover by Coordinator ledger events, never by a recursive file glob.

    The source-specific validator still verifies every selected hash, source
    identity and authoritative ledger record before any model inference.
    """
    if kind not in {"local", "physical"}:
        raise LearningSummaryInputError("Source kind must be local or physical")
    _candidate_pattern(candidate_id)
    root = Path(campaign_dir).resolve(strict=True)
    if not root.is_dir():
        raise LearningSummaryInputError(f"Not a campaign directory: {root}")
    event_name = "PHYSICAL_EVALUATION_ATTACHED" if kind == "physical" else "COMPLETED"
    matches: list[tuple[datetime, Path]] = []
    ledgers = sorted(root.glob("*.jsonl"))
    for ledger in ledgers:
        if ledger.is_symlink():
            raise LearningSummaryInputError(f"Symlinked campaign ledger refused: {ledger}")
        if not ledger.is_file():
            continue
        for lineno, line in enumerate(ledger.read_text(encoding="utf-8").splitlines(), 1):
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise LearningSummaryInputError(f"Invalid JSON ledger: {ledger}:{lineno}") from exc
            if not isinstance(event, dict) or event.get("event") != event_name:
                continue
            if kind == "local" and event.get("disposition") != "EVALUATED":
                continue
            cid = event.get("candidate_id")
            eid = event.get("evaluation_id")
            if candidate_id is not None and cid != candidate_id:
                continue
            if not isinstance(cid, str) or not re.fullmatch(r"[0-9a-f]{12}", cid):
                raise LearningSummaryInputError(f"Invalid candidate in ledger: {ledger}:{lineno}")
            if not isinstance(eid, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,150}", eid):
                raise LearningSummaryInputError(f"Invalid evaluation ID: {ledger}:{lineno}")
            if event.get("campaign_id") != ledger.stem:
                raise LearningSummaryInputError(
                    f"Ledger campaign identity mismatch: {ledger}:{lineno}"
                )
            record_path = root / cid / "learning" / eid / "learning.json"
            matches.append((_recorded_at(record_path), record_path))
    if not matches:
        suffix = f" for candidate {candidate_id}" if candidate_id else ""
        raise LearningSummaryInputError(
            f"No {kind} learning attachment/completion found{suffix} in {root}"
        )
    matches.sort(key=lambda item: item[0])
    if len(matches) > 1 and matches[-1][0] == matches[-2][0]:
        raise LearningSummaryInputError(
            "Ambiguous latest learning timestamp; specify --learning-record"
        )
    return matches[-1][1]


def load_reflection_source(path: str | Path) -> ReflectionSource:
    """Dispatch to the correct, hash-bound evidence loader before inference."""
    supplied = Path(path)
    if supplied.is_symlink() or not supplied.is_file():
        raise LearningSummaryInputError(f"Missing or symlinked learning record: {supplied}")
    record_path = supplied.resolve(strict=True)
    try:
        record = LearningRecord.model_validate_json(record_path.read_text(encoding="utf-8"))
        candidate_root = record_path.parents[2]
        source_root = record_path.parents[3]
        if (
            candidate_root.name != record.candidate_id
            or record_path != candidate_root / "learning" / record.evaluation_id / "learning.json"
        ):
            raise LearningSummaryInputError("Learning record is outside its candidate directory")
        evaluation_path = candidate_root / "evaluations" / record.evaluation_id / "evaluation.json"
        if evaluation_path.is_symlink() or not evaluation_path.is_file():
            raise LearningSummaryInputError(f"Missing or symlinked evaluation: {evaluation_path}")
        evaluation = EvaluationResult.model_validate_json(
            evaluation_path.read_text(encoding="utf-8")
        )
        is_physical = evaluation.overall_status == "ELIGIBLE" or "physical_ppa" in evaluation.stages
        if is_physical:
            feedback = load_attached_feedback(
                record_path,
                context=evaluation.request.design_context,
                output_dir=source_root,
            )
            kind = "PHYSICAL_ATTACHED"
        else:
            seed = load_local_learning(record_path, context=evaluation.request.design_context)
            if seed.evaluation_path != evaluation_path or seed.source_root != source_root:
                raise LearningSummaryInputError("Local replay returned a different evaluation")
            feedback = seed.feedback
            kind = "LOCAL_COMPLETED"
    except (IndexError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        if isinstance(exc, LearningSummaryInputError):
            raise
        raise LearningSummaryInputError(f"Cannot validate learning evidence: {exc}") from exc
    if not isinstance(feedback, str) or not feedback.strip():
        raise LearningSummaryInputError("Evidence validator returned empty feedback")
    return ReflectionSource(
        kind=kind,
        learning_path=record_path,
        evaluation_path=evaluation_path,
        source_root=source_root,
        candidate_id=record.candidate_id,
        deterministic_feedback=feedback,
        evaluation=evaluation,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--learning-record", type=Path)
    selection.add_argument("--latest-physical", type=Path, metavar="CAMPAIGN_DIR")
    selection.add_argument("--latest-local", type=Path, metavar="CAMPAIGN_DIR")
    parser.add_argument("--candidate-id", help="Optional filter for latest-physical/latest-local")
    parser.add_argument("--learner-model", default=os.getenv("RTLOPT_LEARNER_MODEL"))
    parser.add_argument("--learner-base-url", default=os.getenv("RTLOPT_LEARNER_BASE_URL"))
    parser.add_argument(
        "--learner-provider", default=os.getenv("RTLOPT_LEARNER_OPENROUTER_PROVIDER")
    )
    parser.add_argument("--seed", type=int, default=int(os.getenv("RTLOPT_LEARNER_SEED", "11")))
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--timeout-seconds", type=float, default=300)
    parser.add_argument("--api-key-env", default="RTLOPT_LEARNER_API_KEY")
    parser.add_argument("--execute", action="store_true", help="Authorize one paid model inference")
    args = parser.parse_args(argv)
    if args.candidate_id is not None and args.learning_record is not None:
        parser.error("--candidate-id works only with --latest-physical or --latest-local")
    try:
        if args.learning_record is not None:
            path = args.learning_record
        elif args.latest_physical is not None:
            path = find_latest_learning(
                args.latest_physical, kind="physical", candidate_id=args.candidate_id
            )
        else:
            path = find_latest_learning(
                args.latest_local, kind="local", candidate_id=args.candidate_id
            )
        source = load_reflection_source(path)
    except LearningSummaryInputError as exc:
        parser.error(str(exc))

    print("Learning record:", source.learning_path)
    print("Evidence type:", source.kind)
    print("Source candidate:", source.candidate_id)
    print("Evaluator verdict:", source.evaluation.overall_status)
    print("Formal status:", source.evaluation.formal_equivalence.status)
    print("Hash-bound learning evidence: validated")
    if not args.execute:
        print("PREFLIGHT PASS — no inference, Designer generation, EDA or GitHub action")
        return 0
    if not args.learner_model or not args.learner_base_url:
        parser.error("Set RTLOPT_LEARNER_MODEL and RTLOPT_LEARNER_BASE_URL")
    if not os.getenv(args.api_key_env):
        parser.error(f"Set {args.api_key_env} locally; do not paste the API key")
    config = ReflectiveConfig(
        model=args.learner_model,
        base_url=args.learner_base_url,
        provider=args.learner_provider,
        seed=args.seed,
        max_tokens=args.max_tokens,
        timeout_seconds=args.timeout_seconds,
        key_env=args.api_key_env,
    )
    run_id = "learning-summary-" + uuid4().hex[:10]
    ReflectiveLearner(config).refine(
        evaluation_path=source.evaluation_path,
        deterministic_feedback=source.deterministic_feedback,
        output_dir=source.source_root,
        campaign_id=run_id,
        phase="analysis",
    )
    receipt = source.source_root / source.candidate_id / "reflections" / f"{run_id}-analysis.json"
    result = json.loads(receipt.read_text(encoding="utf-8"))
    print("Receipt:", receipt)
    print("Status:", result["status"])
    print("Usage:", (result.get("inference") or {}).get("usage"))
    print("Observed outcome:", result["outcome_evidence"])
    if result.get("learning_summary"):
        print("LLM learning summary (unverified):")
        print(json.dumps(result["learning_summary"], indent=2))
        print("PASS: future Designer hint available from receipt")
        return 0
    print("Fallback reason:", result.get("failure_code", result.get("failure_type")))
    print("Deterministic Learner remains authoritative")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
