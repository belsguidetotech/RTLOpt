"""Load validated design context for RTLOpt agents."""

import hashlib
from pathlib import Path

from agents.schemas import (
    ArtifactRef,
    BaselineReport,
    DesignContext,
)
from rtlbaseline.config import load_design


def sha256_file(path: Path) -> str:
    """Calculate SHA-256 from the exact file bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def artifact_ref(path: str | Path) -> ArtifactRef:
    """Create a verified artifact reference."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Artifact does not exist: {resolved}")
    return ArtifactRef(
        path=str(resolved),
        sha256=sha256_file(resolved),
    )


def optional_artifact_ref(
    path: str | Path | None,
) -> ArtifactRef | None:
    """Create an artifact reference when a file is provided."""
    if path is None:
        return None
    return artifact_ref(path)


def load_design_context(
    manifest_path: str | Path,
    baseline_report_path: str | Path,
) -> DesignContext:
    """Load a validated, immutable reference design context."""
    design = load_design(manifest_path)
    report_path = Path(baseline_report_path).resolve()
    if not report_path.is_file():
        raise FileNotFoundError(f"Baseline report not found: {report_path}")
    baseline = BaselineReport.model_validate_json(report_path.read_text(encoding="utf-8"))
    for field, expected in (
        ("design_id", design.design_id),
        ("top_module", design.top_module),
    ):
        actual = baseline.design.get(field)
        if field == "design_id":
            report_id = baseline.design.get("id")
            if actual is not None and report_id is not None and actual != report_id:
                raise ValueError("Baseline has inconsistent design_id and id fields")
            actual = actual if actual is not None else report_id
        if actual is not None and actual != expected:
            raise ValueError(f"Baseline {field} mismatch: expected {expected!r}, got {actual!r}")
    return DesignContext(
        design_id=design.design_id,
        source=design.source,
        source_kind=design.source_kind,
        source_revision=design.source_revision,
        top_module=design.top_module,
        manifest=artifact_ref(design.manifest_path),
        golden_rtl_files=tuple(artifact_ref(path) for path in design.rtl_files),
        specification=optional_artifact_ref(design.specification),
        testbenches=tuple(artifact_ref(path) for path in design.testbenches),
        constraints=optional_artifact_ref(design.constraints),
        workload=optional_artifact_ref(design.workload),
        baseline_report=artifact_ref(report_path),
    )


def optimization_target(context: DesignContext) -> ArtifactRef:
    """Resolve exactly the manifest-declared editable RTL, not the wrapper."""
    from rtlbaseline.sv_bundle import editable_path

    # Preserve legacy unit fixtures which supply an already frozen single file.
    if len(context.golden_rtl_files) == 1:
        return context.golden_rtl_files[0]
    if artifact_ref(context.manifest.path) != context.manifest:
        raise ValueError("Frozen bundle manifest changed")
    design = load_design(context.manifest.path)
    if (
        design.bundle is None
        or tuple(artifact_ref(p) for p in design.rtl_files) != context.golden_rtl_files
    ):
        raise ValueError("Frozen source inventory differs from bundle")
    return artifact_ref(editable_path(design))
