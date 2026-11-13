"""Convert a designer proposal into a trusted, immutable evaluator agent.
Designer output is untrusted input.
Coordinator owns the design context, evaluation policy, campaign identity,
and the functional testbench oracle."""

import hashlib
from pathlib import Path

from agents.context import artifact_ref, sha256_file
from agents.schemas import (
    CandidateArtifact,
    CandidateProposal,
    DesignContext,
    EvaluationPolicy,
    EvaluationRequest,
)


class CandidateHandoffError(ValueError):
    """A designer output cannot be safely submitted for evaluation."""


EVALUATABLE_STATUSES = frozenset(
    {
        "GENERATED_PREFLIGHT_PASSED",
        "GENERATED_NOT_VERIFIED",
    }
)


def _matching_reference(
    path_text: str, digest: str, expected_path: str, expected_sha: str, name: str
) -> None:
    """Check both the frozen file bytes and the designer's text-derived hash."""
    supplied = Path(path_text)
    try:
        actual = supplied.resolve(strict=True)
        expected = Path(expected_path).resolve(strict=True)
        if actual != expected or sha256_file(actual) != expected_sha:
            raise CandidateHandoffError(f"Designer {name} differs from frozen reference")
        text_hash = hashlib.sha256(actual.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    except (OSError, UnicodeError) as exc:
        raise CandidateHandoffError(f"Cannot read Designer {name}: {exc}") from exc
    if text_hash != digest:
        raise CandidateHandoffError(f"Designer {name} text SHA-256 mismatch")


def build_evaluation_request(
    proposal_path: str | Path,
    *,
    context: DesignContext,
    policy: EvaluationPolicy,
    campaign_id: str,
    evaluation_id: str,
) -> tuple[EvaluationRequest, Path]:
    """Validate a materialized proposal and bind it to Coordinator-owned inputs.
    No EDA command is executed. The evaluator separately validates all frozen
    manifest/testbench hashes immediately before running a tool."""
    path = Path(proposal_path)
    if path.is_symlink():
        raise CandidateHandoffError("Proposal symlinks are not allowed")
    try:
        path = path.resolve(strict=True)
        if path.name != "proposal.json" or not path.is_file():
            raise CandidateHandoffError("Expected a regular proposal.json file")
        proposal = CandidateProposal.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise CandidateHandoffError(f"Invalid Designer proposal: {exc}") from exc
    root = path.parent
    if root.name != proposal.candidate_id:
        raise CandidateHandoffError("Candidate ID does not match attempt directory")
    if proposal.status not in EVALUATABLE_STATUSES:
        raise CandidateHandoffError(f"Designer proposal is not evaluatable: {proposal.status}")
    if proposal.validation_errors or proposal.preflight_status == "FAIL":
        raise CandidateHandoffError("Designer reports failed validation or preflight")
    if proposal.reference_module != context.top_module:
        raise CandidateHandoffError("Designer module differs from frozen top module")
    if len(context.golden_rtl_files) != 1 or context.specification is None:
        raise CandidateHandoffError("Designer requires one golden RTL file and a specification")
    golden = context.golden_rtl_files[0]
    spec = context.specification
    baseline = context.baseline_report
    for name, supplied, digest, expected in (
        ("golden RTL", proposal.reference_rtl, proposal.parent_sha256, golden),
        ("specification", proposal.spec_path, proposal.spec_sha256, spec),
        ("baseline report", proposal.baseline_report, proposal.baseline_report_sha256, baseline),
    ):
        _matching_reference(supplied, digest, expected.path, expected.sha256, name)
    candidate_path = Path(proposal.rtl_path)
    if candidate_path.is_symlink():
        raise CandidateHandoffError("Candidate RTL symlinks are not allowed")
    try:
        candidate_path = candidate_path.resolve(strict=True)
        if not candidate_path.is_relative_to(root) or not candidate_path.is_file():
            raise CandidateHandoffError("Candidate RTL escapes its attempt directory")
        if candidate_path.suffix.lower() not in {".v", ".sv"}:
            raise CandidateHandoffError("Candidate RTL must be .v or .sv")
        if sha256_file(candidate_path) != proposal.candidate_sha256:
            raise CandidateHandoffError("Designer candidate SHA-256 mismatch")
    except OSError as exc:
        raise CandidateHandoffError(f"Cannot read Designer candidate RTL: {exc}") from exc

    candidate = CandidateArtifact(
        candidate_id=proposal.candidate_id,
        design_id=context.design_id,
        top_module=context.top_module,
        source_format="designer_proposal",
        rtl_files=(artifact_ref(candidate_path),),
        proposal=artifact_ref(path),
    )
    request = EvaluationRequest(
        evaluation_id=evaluation_id,
        campaign_id=campaign_id,
        attempt_id=proposal.candidate_id,
        candidate=candidate,
        design_context=context,
        policy=policy,
    )
    return request, root
