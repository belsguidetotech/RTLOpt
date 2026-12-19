"""Validate a candidate and its frozen benchmark inputs before EDA execution."""

import hashlib
import re
from dataclasses import dataclass, replace
from pathlib import Path

from agents.context import sha256_file
from agents.schemas import ArtifactRef, EvaluationRequest
from rtlbaseline.config import DesignConfig, load_design
from rtlbaseline.sv_bundle import editable_path, module_names, replace_editable


class CandidateValidationError(ValueError):
    """An untrusted candidate or its reference context failed validation."""


# Generated RTL must be standalone and cannot customize EDA behavior or the oracle.
_PURE_SYSTEM_FUNCTIONS = frozenset(
    {
        "$bits",
        "$clog2",
        "$countones",
        "$dimensions",
        "$high",
        "$left",
        "$low",
        "$onehot",
        "$onehot0",
        "$right",
        "$signed",
        "$size",
        "$unsigned",
    }
)


def validate_rtl_source(rtl: str) -> None:
    for token in re.findall(
        r'"(?:\\.|[^"\\])*"|/\*.*?\*/|//[^\n]*|\(\*.*?\*\)|`[A-Za-z_][\w]*|(?<![\w$])\$[A-Za-z_][\w]*',
        rtl,
        re.S,
    ):
        if token.startswith(("/*", "//", "(*")):
            if re.search(
                r"translate_(?:off|on)|full_case|parallel_case|blackbox|whitebox", token, re.I
            ):
                raise CandidateValidationError("Candidate contains a tool control directive")
        elif token.startswith("`") and token not in {"`timescale", "`default_nettype"}:
            raise CandidateValidationError(
                f"Candidate uses unsupported preprocessor directive {token}"
            )
        elif token.startswith("$") and token not in _PURE_SYSTEM_FUNCTIONS:
            raise CandidateValidationError(
                f"Candidate uses unsupported system function or task {token}"
            )


def validate_bundle_candidate(reference: DesignConfig, source: str) -> None:
    if reference.bundle is None:
        validate_rtl_source(source)
        return
    original = editable_path(reference).read_bytes().decode("utf-8")
    # Exact source copies are a calibration control; generated edits may not
    # introduce conditional compilation, file IO, tool controls or new modules.
    if source == original:
        return
    validate_rtl_source(source)
    tokens = re.sub(r'"(?:\\.|[^"\\])*"|/\*.*?\*/|//[^\n]*', " ", source, flags=re.S)
    if "`" in tokens or re.search(r"\b(?:bind|config|program|checker|package|interface)\b", tokens):
        raise CandidateValidationError(
            "Bundle edits may not introduce directives or extra design units"
        )
    if sorted(module_names(source)) != sorted(module_names(original)):
        raise CandidateValidationError("Candidate changed the editable module set")


@dataclass(frozen=True)
class ValidatedCandidate:
    """Verified paths and separate configs for reference and candidate stages."""

    request: EvaluationRequest
    candidate_root: Path
    candidate_files: tuple[Path, ...]
    reference_config: DesignConfig
    candidate_config: DesignConfig


def _verified_reference(ref: ArtifactRef, name: str) -> Path:
    """Recheck exact bytes, not merely the hash string's syntax."""
    path = Path(ref.path)
    if not path.is_absolute():
        raise CandidateValidationError(f"Frozen {name} path must be absolute: {ref.path}")
    try:
        resolved = path.resolve(strict=True)
        if not resolved.is_file():
            raise CandidateValidationError(f"Frozen {name} is not a file: {resolved}")
        actual_hash = sha256_file(resolved)
    except OSError as exc:
        raise CandidateValidationError(f"Cannot read frozen {name}: {ref.path}") from exc
    if actual_hash != ref.sha256:
        raise CandidateValidationError(f"Frozen {name} SHA-256 mismatch: {resolved}")
    return resolved


def _check_manifest_reference(
    name: str, provided: ArtifactRef | None, expected: Path | None
) -> None:
    if (provided is None) != (expected is None):
        raise CandidateValidationError(f"Frozen {name} differs from design manifest")
    if provided is not None and expected is not None:
        if _verified_reference(provided, name) != expected.resolve(strict=True):
            raise CandidateValidationError(f"Frozen {name} path differs from design manifest")


def validate_candidate(
    request: EvaluationRequest, *, candidate_root: str | Path
) -> ValidatedCandidate:
    """Verify all frozen references and restrict candidate RTL to its own directory.

    The candidate's source format may vary, but its input adapter must first
    materialize canonical RTL files with SHA-256 references. This function does
    not execute candidate code or decide any evaluation outcome.
    """
    if not isinstance(request, EvaluationRequest):
        raise TypeError("request must be an EvaluationRequest")

    context = request.design_context
    manifest_path = _verified_reference(context.manifest, "manifest")
    try:
        reference = load_design(manifest_path)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise CandidateValidationError(f"Cannot load frozen design manifest: {exc}") from exc

    for field in ("design_id", "source", "source_kind", "source_revision", "top_module"):
        if getattr(reference, field) != getattr(context, field):
            raise CandidateValidationError(f"Frozen design {field} differs from manifest")
    if len(context.golden_rtl_files) != len(reference.rtl_files):
        raise CandidateValidationError("Frozen golden RTL file count differs from manifest")
    if len(context.testbenches) != len(reference.testbenches):
        raise CandidateValidationError("Frozen testbench file count differs from manifest")
    for i, (provided, expected) in enumerate(
        zip(context.golden_rtl_files, reference.rtl_files, strict=True)
    ):
        _check_manifest_reference(f"golden RTL {i}", provided, expected)
    for i, (provided, expected) in enumerate(
        zip(context.testbenches, reference.testbenches, strict=True)
    ):
        _check_manifest_reference(f"testbench {i}", provided, expected)
    for name in ("specification", "constraints", "workload"):
        _check_manifest_reference(name, getattr(context, name), getattr(reference, name))
    _verified_reference(context.baseline_report, "baseline report")

    try:
        root = Path(candidate_root).resolve(strict=True)
    except OSError as exc:
        raise CandidateValidationError("Candidate root does not exist") from exc
    if not root.is_dir():
        raise CandidateValidationError("Candidate root must be a directory")
    benchmark_dir = reference.manifest_path.parent.resolve()
    if root.is_relative_to(benchmark_dir) or benchmark_dir.is_relative_to(root):
        raise CandidateValidationError("Candidate root overlaps frozen benchmark inputs")

    if reference.bundle is not None and len(request.candidate.rtl_files) != 1:
        raise CandidateValidationError("Bundle candidate must replace exactly one editable file")
    paths: list[Path] = []
    for ref in request.candidate.rtl_files:
        supplied = Path(ref.path)
        raw_path = supplied if supplied.is_absolute() else root / supplied
        try:
            resolved = raw_path.resolve(strict=True)
            if not resolved.is_relative_to(root):
                raise CandidateValidationError(f"Candidate RTL escapes candidate root: {ref.path}")
            if not resolved.is_file() or resolved.suffix.lower() not in {".v", ".sv"}:
                raise CandidateValidationError(
                    f"Candidate RTL must be a .v or .sv file: {ref.path}"
                )
            if raw_path.is_symlink():
                raise CandidateValidationError(
                    f"Candidate RTL symlinks are not allowed: {ref.path}"
                )
            source = resolved.read_bytes()
            actual_hash = hashlib.sha256(source).hexdigest()
            validate_bundle_candidate(reference, source.decode("utf-8"))
        except OSError as exc:
            raise CandidateValidationError(f"Cannot read candidate RTL: {ref.path}") from exc
        if actual_hash != ref.sha256:
            raise CandidateValidationError(f"Candidate RTL SHA-256 mismatch: {ref.path}")
        if resolved in paths:
            raise CandidateValidationError(f"Duplicate resolved candidate RTL file: {ref.path}")
        paths.append(resolved)

    candidate_config = (
        replace_editable(reference, paths[0])
        if reference.bundle is not None
        else replace(reference, rtl_files=tuple(paths))
    )
    return ValidatedCandidate(
        request=request,
        candidate_root=root,
        candidate_files=tuple(paths),
        reference_config=reference,
        candidate_config=candidate_config,
    )
