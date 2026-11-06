"""Typed data contracts for RTLOpt agents.
Initial schemas reflect existing designer and rtlbaseline artifacts.
Evaluation-specific contracts will be added incrementally.
"""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

SHA256 = Annotated[
    str,
    StringConstraints(pattern=r"^[0-9a-f]{64}$"),
]


class CandidateProposal(BaseModel):
    """Existing Designer proposal.json contract."""

    model_config = ConfigDict(extra="forbid")
    candidate_id: str = Field(pattern=r"^[0-9a-f]{12}$")

    model: str
    reference_module: str

    reference_rtl: str
    spec_path: str
    baseline_report: str
    rtl_path: str

    hypothesis: str

    parent_sha256: SHA256
    spec_sha256: SHA256
    baseline_report_sha256: SHA256
    candidate_sha256: SHA256

    finish_reason: str | None
    repair_count: int = Field(ge=0)

    preflight_status: str
    preflight_error: str | None

    validation_errors: list[str]
    status: str


class BaselineReport(BaseModel):
    """Existing rtlbaseline baseline_report.json contract."""

    model_config = ConfigDict(extra="forbid")
    schema_version: str
    created_at_utc: str
    overall_status: str
    design: dict[str, Any]
    compilation: dict[str, Any]
    functional_validation: dict[str, Any]
    generic_synthesis: dict[str, Any]
    technology_mapping: dict[str, Any]
    formal_equivalence: dict[str, Any]
    physical_ppa: dict[str, Any]
    power: dict[str, Any]
    energy: dict[str, Any]
    reproducibility: dict[str, Any]


class ArtifactRef(BaseModel):
    """Reference to an immutable input or evidence artifact."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )
    path: str
    sha256: SHA256


class DesignContext(BaseModel):
    """Frozen reference inputs for one RTL optimization campaign.
    This describes the reference design, not an optimized candidate."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )
    design_id: str
    source: str
    source_kind: str
    source_revision: str | None = None
    top_module: str
    manifest: ArtifactRef
    golden_rtl_files: tuple[ArtifactRef, ...] = Field(min_length=1)
    specification: ArtifactRef | None = None
    testbenches: tuple[ArtifactRef, ...] = ()
    constraints: ArtifactRef | None = None
    workload: ArtifactRef | None = None
    baseline_report: ArtifactRef


class DesignerRunMetadata(BaseModel):
    """Reproducibility metadata for one Designer execution."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"

    candidate_id: str = Field(pattern=r"^[0-9a-f]{12}$")

    created_at_utc: datetime

    git_commit: str | None
    designer_sha256: SHA256
    config_sha256: SHA256

    model: str
    model_revision: str | None

    seed: int
    temperature: float
    max_tokens: int = Field(gt=0)
    max_model_len: int = Field(gt=0)
    gpu_memory_utilization: float = Field(gt=0, le=1)

    python_version: str
    platform: str

    vllm_version: str | None
    academy_version: str | None
    torch_version: str | None
    cuda_version: str | None

    gpu_names: list[str]
