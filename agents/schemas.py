"""Typed, serializable contracts for RTLOpt agents and evaluations."""

from datetime import datetime
from math import isclose
from typing import Annotated, Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from agents.behavioral_contract import BehavioralContract

SHA256 = Annotated[
    str,
    StringConstraints(pattern=r"^[0-9a-f]{64}$"),
]

EvaluationID = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"),
]
StageName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
PositiveSeconds = Annotated[float, Field(gt=0, allow_inf_nan=False)]
StageStatus = Literal["PASS", "FAIL", "TIMEOUT", "INCONCLUSIVE", "ERROR", "NOT_RUN", "UNAVAILABLE"]
FormalStatus = Literal[
    "PROVED", "FAIL", "TIMEOUT", "INCONCLUSIVE", "ERROR", "NOT_RUN", "UNAVAILABLE"
]
MetricStatus = Literal["MEASURED", "NOT_MEASURED", "INVALID"]
EvaluationStatus = Literal[
    "INVALID_INPUT", "REJECTED", "UNVERIFIED", "VERIFIED", "ELIGIBLE", "ERROR", "INCOMPLETE"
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

    # Optional immutable fingerprint of the Learner guidance used for this attempt.
    learning_feedback_sha256: SHA256 | None = None
    optimization_context_sha256: SHA256 | None = None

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

    # Optional fields keep historical run_metadata.json files readable.
    inference_provider: str | None = None
    inference_endpoint: str | None = None
    inference_calls_sha256: SHA256 | None = None


class CandidateArtifact(BaseModel):
    """Normalized, materialized RTL input, independent of its generator's format.

    A later input adapter checks file contents, trusted roots, and hashes. This
    pure schema validates only the serialized contract and cross-field identity.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    candidate_id: EvaluationID
    design_id: str = Field(min_length=1)
    top_module: str = Field(min_length=1)
    source_format: Literal["designer_proposal", "rtl_files", "patch"]
    rtl_files: tuple[ArtifactRef, ...] = Field(min_length=1)
    parent_candidate_id: EvaluationID | None = None
    proposal: ArtifactRef | None = None

    @model_validator(mode="after")
    def check_unique_files(self) -> Self:
        paths = [file.path for file in self.rtl_files]
        if any(not path.strip() for path in paths) or len(paths) != len(set(paths)):
            raise ValueError("Candidate RTL paths must be nonempty and unique")
        if self.parent_candidate_id == self.candidate_id:
            raise ValueError("A candidate cannot be its own parent")
        return self


class EvaluationPolicy(BaseModel):
    """Frozen campaign gate selection and execution limits (not an LLM decision)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    enabled_stages: tuple[StageName, ...] = (
        "input_validation",
        "compilation",
        "functional_simulation",
        "formal_equivalence",
        "generic_synthesis",
    )
    required_gates: tuple[StageName, ...] = (
        "compilation",
        "functional_simulation",
        "formal_equivalence",
    )
    stage_timeouts_seconds: dict[StageName, PositiveSeconds] = Field(default_factory=dict)
    total_timeout_seconds: PositiveSeconds = 1800
    stop_on_first_failure: bool = True
    synthesize_after_unproved: bool = False
    require_formal_proof_for_ppa: bool = True
    require_physical_ppa_for_eligibility: bool = False

    @model_validator(mode="after")
    def check_stages(self) -> Self:
        enabled = set(self.enabled_stages)
        if len(enabled) != len(self.enabled_stages):
            raise ValueError("Enabled evaluation stages must be unique")
        if len(set(self.required_gates)) != len(self.required_gates):
            raise ValueError("Required gates must be unique")
        if not set(self.required_gates).issubset(enabled):
            raise ValueError("Required gates must also be enabled")
        if not set(self.stage_timeouts_seconds).issubset(enabled):
            raise ValueError("Stage timeouts must refer to enabled stages")
        if self.require_formal_proof_for_ppa and "physical_ppa" in enabled:
            if "formal_equivalence" not in self.required_gates:
                raise ValueError("Physical PPA policy requires formal equivalence as a gate")
        if self.require_physical_ppa_for_eligibility and "physical_ppa" not in self.required_gates:
            raise ValueError("Physical eligibility requires physical_ppa as a gate")
        return self


class EvaluationRequest(BaseModel):
    """One candidate evaluated against an explicitly frozen design and policy."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    evaluation_id: EvaluationID
    campaign_id: EvaluationID
    attempt_id: EvaluationID
    candidate: CandidateArtifact
    design_context: DesignContext
    policy: EvaluationPolicy

    @model_validator(mode="after")
    def check_design_identity(self) -> Self:
        if self.candidate.design_id != self.design_context.design_id:
            raise ValueError("Candidate design_id does not match the frozen design context")
        if self.candidate.top_module != self.design_context.top_module:
            raise ValueError("Candidate top_module does not match the frozen design context")
        return self


class StageResult(BaseModel):
    """Execution evidence for one deterministic tool stage."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: StageStatus
    tool: str | None = None
    tool_version: str | None = None
    duration_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    exit_code: int | None = None
    log: ArtifactRef | None = None
    artifacts: tuple[ArtifactRef, ...] = ()
    reason: str | None = None


class FormalResult(BaseModel):
    """Formal proof outcomes deliberately differ from simulation PASS/FAIL."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: FormalStatus
    engine: str | None = None
    proof_method: str | None = None
    duration_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    log: ArtifactRef | None = None
    counterexample: ArtifactRef | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def check_proof_claim(self) -> Self:
        if self.status == "PROVED" and self.counterexample is not None:
            raise ValueError("A proved-equivalent result cannot contain a counterexample")
        return self


class MetricResult(BaseModel):
    """A measured or explicitly unavailable metric with its measurement basis."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: MetricStatus
    value: float | None = Field(default=None, allow_inf_nan=False)
    unit: str = Field(min_length=1)
    endpoint: str | None = None  # e.g. mapped_pre_layout, placed, routed
    method: str | None = None
    settings_sha256: SHA256 | None = None
    evidence: ArtifactRef | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def check_measurement_evidence(self) -> Self:
        if self.status == "MEASURED":
            if self.value is None:
                raise ValueError("A measured metric requires a numeric value")
            if not self.endpoint or not self.method or self.settings_sha256 is None:
                raise ValueError("A measured metric requires endpoint, method, and settings hash")
            if self.evidence is None:
                raise ValueError("A measured metric requires supporting evidence")
        elif self.value is not None:
            raise ValueError("Unavailable or invalid metrics cannot claim a numeric value")
        return self


class MetricComparison(BaseModel):
    """Like-for-like candidate-minus-baseline comparison for one PPA metric."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["COMPARABLE", "NOT_COMPARABLE", "NOT_MEASURED"]
    baseline: MetricResult
    candidate: MetricResult
    absolute_change: float | None = Field(default=None, allow_inf_nan=False)
    relative_change_pct: float | None = Field(default=None, allow_inf_nan=False)
    reason: str | None = None

    @model_validator(mode="after")
    def check_comparison(self) -> Self:
        if self.status != "COMPARABLE":
            if self.absolute_change is not None or self.relative_change_pct is not None:
                raise ValueError("An incomparable metric cannot claim a numerical improvement")
            return self
        if self.baseline.status != "MEASURED" or self.candidate.status != "MEASURED":
            raise ValueError("Comparison requires two measured metrics")
        for field in ("unit", "endpoint", "method", "settings_sha256"):
            if getattr(self.baseline, field) != getattr(self.candidate, field):
                raise ValueError(f"Comparison has mismatched measurement {field}")
        assert self.baseline.value is not None and self.candidate.value is not None
        expected_change = self.candidate.value - self.baseline.value
        if self.absolute_change is not None and not isclose(
            self.absolute_change, expected_change, rel_tol=1e-9, abs_tol=1e-12
        ):
            raise ValueError("Absolute change does not match the measured values")
        if self.relative_change_pct is not None:
            if self.baseline.value == 0:
                raise ValueError("Relative change is undefined for a zero baseline")
            expected_pct = 100 * expected_change / self.baseline.value
            if not isclose(self.relative_change_pct, expected_pct, rel_tol=1e-9, abs_tol=1e-9):
                raise ValueError("Relative change does not match the measured values")
        return self


class PPAComparison(BaseModel):
    """Separate mapped and physical metrics using each metric's endpoint."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    metrics: dict[str, MetricComparison] = Field(min_length=1)
    reason: str | None = None


class EvaluationResult(BaseModel):
    """Self-contained candidate verdict, including the frozen input references."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    request: EvaluationRequest
    evaluation_id: EvaluationID
    campaign_id: EvaluationID
    attempt_id: EvaluationID
    candidate_id: EvaluationID
    design_id: str = Field(min_length=1)
    created_at_utc: AwareDatetime
    overall_status: EvaluationStatus
    stages: dict[StageName, StageResult] = Field(default_factory=dict)
    formal_equivalence: FormalResult = Field(default_factory=lambda: FormalResult(status="NOT_RUN"))
    metrics: dict[str, MetricResult] = Field(default_factory=dict)
    ppa_comparison: PPAComparison | None = None
    generic_cell_count: MetricComparison | None = None
    evidence: tuple[ArtifactRef, ...] = ()
    reason: str | None = None

    @model_validator(mode="after")
    def check_eligibility_claims(self) -> Self:
        for field in ("evaluation_id", "campaign_id", "attempt_id"):
            if getattr(self, field) != getattr(self.request, field):
                raise ValueError(f"Evaluation result {field} must match its request")
        if self.candidate_id != self.request.candidate.candidate_id:
            raise ValueError("Evaluation result candidate_id must match its request")
        if self.design_id != self.request.design_context.design_id:
            raise ValueError("Evaluation result design_id must match its request")
        if self.overall_status in {"VERIFIED", "ELIGIBLE"}:
            if self.formal_equivalence.status != "PROVED":
                raise ValueError("Verified candidates require a formal proof")
            for stage in ("compilation", "functional_simulation"):
                result = self.stages.get(stage)
                if result is None or result.status != "PASS":
                    raise ValueError(f"Verified candidates require a passing {stage} stage")
        if self.overall_status == "ELIGIBLE":
            for stage in self.request.policy.required_gates:
                if stage == "formal_equivalence":
                    if self.formal_equivalence.status != "PROVED":
                        raise ValueError("Eligibility requires formal proof")
                elif stage not in self.stages or self.stages[stage].status != "PASS":
                    raise ValueError(f"Eligibility requires a passing {stage} gate")
            if self.ppa_comparison is None or not any(
                metric.status == "COMPARABLE" for metric in self.ppa_comparison.metrics.values()
            ):
                raise ValueError("Eligible candidates require at least one comparable PPA metric")
            if self.request.policy.require_physical_ppa_for_eligibility and not any(
                metric.status == "COMPARABLE"
                and metric.candidate.endpoint in {"placed", "routed", "post_route", "post_layout"}
                for metric in self.ppa_comparison.metrics.values()
            ):
                raise ValueError("Physical eligibility requires a comparable physical PPA metric")
        return self


class LearningRecord(BaseModel):
    """Evidence-grounded feedback for the next Designer attempt.

    The Learner may recommend a strategy, but cannot alter evaluation policy or
    reclassify a tool result. Only comparable PPA changes are recorded here.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    campaign_id: EvaluationID
    attempt_id: EvaluationID
    candidate_id: EvaluationID
    evaluation_id: EvaluationID
    recorded_at_utc: AwareDatetime
    proposal: ArtifactRef
    evaluation: ArtifactRef
    hypothesis: str
    evaluation_status: EvaluationStatus
    formal_status: FormalStatus
    stage_statuses: dict[StageName, StageStatus]
    generic_cell_count_change: float | None = Field(default=None, allow_inf_nan=False)
    comparable_ppa_changes: dict[str, Annotated[float, Field(allow_inf_nan=False)]] = Field(
        default_factory=dict
    )
    next_action: Literal[
        "FIX_CORRECTNESS", "ESTABLISH_PROOF", "MEASURE_PPA", "REVIEW_TRADEOFF", "INVESTIGATE_ERROR"
    ]
    finding: str
    feedback_for_designer: str = Field(min_length=1, max_length=2048)


class ExperimentSettings(BaseModel):
    """Immutable admission record for one independently budgeted trial."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal["rtlrecipe.experiment.v1"] = "rtlrecipe.experiment.v1"
    campaign_id: EvaluationID
    runtime_revision: str
    source_files: dict[str, SHA256]
    design: DesignContext
    policy: EvaluationPolicy
    testbench_top: str
    success_marker: str
    liberty: ArtifactRef | None = None
    model: dict[str, Any]
    toolchain: dict[str, Any]
    physical: dict[str, Any] | None = None
    attempt_budget: int = Field(ge=1, le=100)
    no_gain_patience: int = Field(ge=1, le=100)
    stop_policy: Literal["fixed_budget", "adaptive_budget"] = "adaptive_budget"
    feedback_mode: Literal["auto", "none"] = "auto"
    optimization_parent: Literal["golden", "pareto"] = "golden"
    experience_chars: int = Field(default=65536, ge=4096, le=1000000)
    experience_sources: tuple[ArtifactRef, ...] = ()
    behavioral_contract: BehavioralContract | None = None


class ExperimentResult(BaseModel):
    """Final decision and integrity references for a completed trial."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal["rtlrecipe.result.v1", "rtlrecipe.result.v2"] = "rtlrecipe.result.v1"
    campaign_id: EvaluationID
    completed_at_utc: AwareDatetime
    experiment: ArtifactRef
    ledger: ArtifactRef
    attempts_started: int = Field(ge=0, le=100)
    stop_reason: Literal["BUDGET_EXHAUSTED", "NO_IMPROVEMENT", "REPEATED", "INFERENCE_FAILED"]
    objective: Literal["GENERIC_CELL_COUNT", "MAPPED_CELL_AREA", "ROUTED_PARETO"]
    selected_candidate_ids: tuple[EvaluationID, ...]
    status: Literal[
        "IMPROVEMENT",
        "NO_ELIGIBLE_IMPROVEMENT",
        "TRADEOFF",
        "REGRESSION",
        "NO_GAIN",
        "NOT_MEASURED",
    ]
    campaign_status: Literal["COMPLETE", "INCOMPLETE"] | None = None
    measured_candidate_count: int = Field(default=0, ge=0)
    measured_improvement_candidate_ids: tuple[EvaluationID, ...] = ()
    exploration_candidate_ids: tuple[EvaluationID, ...] = ()
    measured_summary: dict[str, Any] | None = None
    evidence: tuple[ArtifactRef, ...]

    @model_validator(mode="after")
    def check_selection(self) -> Self:
        if self.schema_version == "rtlrecipe.result.v1":
            if self.status not in {"IMPROVEMENT", "NO_ELIGIBLE_IMPROVEMENT"} or (
                (self.status == "IMPROVEMENT") != bool(self.selected_candidate_ids)
            ):
                raise ValueError("Legacy result status and selected candidates disagree")
        else:
            if (
                self.campaign_status is None
                or self.measured_summary is None
                or self.selected_candidate_ids
            ):
                raise ValueError(
                    "Results-only v2 requires measured summary and no independent promotion"
                )
            if self.status != self.measured_summary.get("verdict") or (
                (self.status == "IMPROVEMENT") != bool(self.measured_improvement_candidate_ids)
            ):
                raise ValueError("Measured verdict and measured candidates disagree")
            if (
                tuple(self.measured_summary.get("improved_ids", ()))
                != self.measured_improvement_candidate_ids
            ):
                raise ValueError("Measured improvement IDs disagree")
            if (
                tuple(self.measured_summary.get("frontier_ids", ()))
                != self.exploration_candidate_ids
            ):
                raise ValueError("Exploration IDs disagree")
            if (
                len(self.measured_summary.get("candidate_verdicts", {}))
                != self.measured_candidate_count
            ):
                raise ValueError("Measured count disagrees")
        return self


class CampaignEvent(BaseModel):
    """Common envelope and integrity references for a campaign ledger entry."""

    model_config = ConfigDict(extra="allow", frozen=True)
    schema_version: Literal["rtlrecipe.event.v1"]
    event: Literal[
        "STARTED",
        "COMPLETED",
        "INTERRUPTED",
        "INFERENCE_FAILED",
        "PHYSICAL_EVALUATION_ATTACHED",
        "REFLECTED",
        "DECISION",
    ]
    campaign_id: EvaluationID
    campaign_signature: SHA256
    created_at_utc: AwareDatetime
    iteration: int = Field(ge=0, le=100)
    attempt_id: EvaluationID | None = None
    candidate_id: EvaluationID | None = None
    candidate_sha256: SHA256 | None = None
    artifacts: dict[str, ArtifactRef] | None = None
    evidence_sha256: SHA256 | None = None
    candidates: tuple[EvaluationID, ...] | None = None
