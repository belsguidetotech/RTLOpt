"""Deterministic, evidence_first execution of an RTL evaluation policy.
Each evaluation is stored in a new, append-only run directory."""

import hashlib
import json
import math
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from agents.candidate_validation import CandidateValidationError
from agents.context import artifact_ref
from agents.evaluation_tools import CandidateToolAdapter
from agents.physical_evidence import ingest_paired_ppa
from agents.schemas import (
    ArtifactRef,
    BaselineReport,
    EvaluationRequest,
    EvaluationResult,
    FormalResult,
    MetricComparison,
    MetricResult,
    PPAComparison,
    StageResult,
)

STAGE_ORDER = (
    "compilation",
    "functional_simulation",
    "formal_equivalence",
    "generic_synthesis",
    "technology_mapping",
    "physical_ppa",
)

DEFAULT_TIMEOUTS = {
    "compilation": 120,
    "functional_simulation": 120,
    "formal_equivalence": 300,
    "generic_synthesis": 300,
    "technology_mapping": 300,
    "physical_ppa": 120,
}


def _empty_metrics() -> dict[str, MetricResult]:
    """Do not confuse an absent physical flow with zero area, power, or energy."""
    return {
        "mapped_standard_cell_area_um2": MetricResult(status="NOT_MEASURED", unit="um2"),
        "placed_cell_area_um2": MetricResult(status="NOT_MEASURED", unit="um2"),
        "final_stdcell_area_um2": MetricResult(status="NOT_MEASURED", unit="um2"),
        "setup_wns_ns": MetricResult(status="NOT_MEASURED", unit="ns"),
        "hold_wns_ns": MetricResult(status="NOT_MEASURED", unit="ns"),
        "estimated_fmax_mhz": MetricResult(status="NOT_MEASURED", unit="MHz"),
        "critical_path_delay_ns": MetricResult(status="NOT_MEASURED", unit="ns"),
        "power_mw": MetricResult(status="NOT_MEASURED", unit="mW"),
        "energy_pj_per_operation": MetricResult(status="NOT_MEASURED", unit="pJ/operation"),
    }


def _write_json(path: Path, value: Any) -> ArtifactRef:
    """Write a new evidence record automatically, never overwrite a prior record."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"Evaluation evidence already exists: {path}")
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(value, handle, indent=2, sort_keys=True, allow_nan=False)
            handle.write("\n")
        if path.exists():
            raise FileExistsError(f"Evaluation evidence already exists: {path}")
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return artifact_ref(path)


def _log_ref(raw: dict[str, Any], candidate_root: Path) -> ArtifactRef | None:
    """Retain logs only when they exist inside the candidate attempt root."""
    execution = raw.get("execution") or raw.get("compilation") or {}
    if not isinstance(execution, dict):
        return None
    log_name = execution.get("log_file")
    if not isinstance(log_name, str):
        return None
    path = Path(log_name).resolve()
    if path.is_file() and path.is_relative_to(candidate_root):
        return artifact_ref(path)
    return None


def _stage_result(raw: dict[str, Any], evidence: ArtifactRef, candidate_root: Path) -> StageResult:
    status = raw.get("status")
    if status not in {"PASS", "FAIL", "TIMEOUT", "INCONCLUSIVE", "ERROR", "NOT_RUN", "UNAVAILABLE"}:
        status = "ERROR"
    execution = raw.get("execution") or raw.get("compilation") or {}
    if not isinstance(execution, dict):
        execution = {}
    duration = execution.get("duration_seconds")
    if not isinstance(duration, (float, int)) or not math.isfinite(duration) or duration < 0:
        duration = None
    return StageResult(
        status=status,
        tool=raw.get("tool") if isinstance(raw.get("tool"), str) else None,
        tool_version=raw.get("tool_version") if isinstance(raw.get("tool_version"), str) else None,
        duration_seconds=duration,
        exit_code=(
            execution.get("returncode") if isinstance(execution.get("returncode"), int) else None
        ),
        log=_log_ref(raw, candidate_root),
        artifacts=(evidence,),
        reason=raw.get("reason") or raw.get("error") or raw.get("parse_error"),
    )


def _formal_result(raw: dict[str, Any], stage: StageResult) -> FormalResult:
    """EQY NOT_PROVEN must not become a false mismatch or successful proof."""
    mapping = {
        "PASS": "PROVED",
        "FAIL": "FAIL",
        "NOT_PROVEN": "INCONCLUSIVE",
        "INCONCLUSIVE": "INCONCLUSIVE",
        "TIMEOUT": "TIMEOUT",
        "NOT_RUN": "NOT_RUN",
        "UNAVAILABLE": "UNAVAILABLE",
        "ERROR": "ERROR",
    }
    source_status = raw.get("status")
    status = mapping.get(source_status, "ERROR")
    reason = raw.get("reason")
    if status == "INCONCLUSIVE" and not reason:
        reason = "EQY did not prove or disprove equivalence"
    if source_status not in mapping:
        reason = f"Unknown formal backend status: {source_status!r}"
    configuration = raw.get("configuration")
    depth = configuration.get("depth") if isinstance(configuration, dict) else None
    return FormalResult(
        status=status,
        engine=raw.get("tool") if isinstance(raw.get("tool"), str) else "eqy",
        proof_method=f"EQY induction depth {depth}" if isinstance(depth, int) else None,
        duration_seconds=stage.duration_seconds,
        log=stage.log,
        reason=reason,
    )


def _settings_digest(raw: dict[str, Any], request: EvaluationRequest) -> str | None:
    """Fingerprint comparable mapped settings; omit candidate RTL hashes."""
    liberty = raw.get("liberty")
    if not isinstance(liberty, dict):
        return None
    library_hash = liberty.get("sha256")
    method = raw.get("method")
    version = raw.get("tool_version")
    if not (
        isinstance(library_hash, str)
        and len(library_hash) == 64
        and all(character in "0123456789abcdef" for character in library_hash)
        and isinstance(method, str)
        and method
        and isinstance(version, str)
        and version
    ):
        return None
    comparable_settings = {
        "method": method,
        "yosys_version": version,
        "liberty_sha256": library_hash,
        "top_module": request.design_context.top_module,
        "constraints_sha256": (
            request.design_context.constraints.sha256
            if request.design_context.constraints is not None
            else None
        ),
    }
    encoded = json.dumps(comparable_settings, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _mapped_area(
    raw: dict[str, Any], request: EvaluationRequest, evidence: ArtifactRef
) -> MetricResult:
    unavailable = MetricResult(status="NOT_MEASURED", unit="um2")
    if raw.get("status") != "PASS":
        return unavailable
    stats = raw.get("statistics")
    if not isinstance(stats, dict):
        return unavailable
    area = stats.get("standard_cell_area_um2")
    settings = _settings_digest(raw, request)
    if (
        isinstance(area, bool)
        or not isinstance(area, (float, int))
        or not math.isfinite(area)
        or area <= 0
        or settings is None
    ):
        return unavailable
    return MetricResult(
        status="MEASURED",
        value=float(area),
        unit="um2",
        endpoint="mapped_pre_layout",
        method=raw["method"],
        settings_sha256=settings,
        evidence=evidence,
    )


def _compare_metrics(baseline: MetricResult, candidate: MetricResult) -> MetricComparison:
    if candidate.status != "MEASURED" or baseline.status != "MEASURED":
        return MetricComparison(
            status="NOT_MEASURED",
            baseline=baseline,
            candidate=candidate,
            reason="One or both measurements are unavailable",
        )
    if candidate.settings_sha256 != baseline.settings_sha256:
        return MetricComparison(
            status="NOT_COMPARABLE",
            baseline=baseline,
            candidate=candidate,
            reason="Measurement settings or tool versions differ",
        )
    assert candidate.value is not None and baseline.value is not None
    change = candidate.value - baseline.value
    return MetricComparison(
        status="COMPARABLE",
        baseline=baseline,
        candidate=candidate,
        absolute_change=change,
        relative_change_pct=100 * change / baseline.value if baseline.value else None,
    )


def _generic_cell_count(raw: dict[str, Any], evidence: ArtifactRef) -> MetricResult:
    stats = raw.get("generic_synthesis_stats") or {}
    value = stats.get("total_cells")
    if (
        raw.get("status") != "PASS"
        or type(value) is not int
        or value < 0
        or not raw.get("tool_version")
        or raw.get("synthesis_kind") != "generic"
    ):
        return MetricResult(status="NOT_MEASURED", unit="cells")
    settings = {
        name: raw.get(name) for name in ("tool", "tool_version", "top_module", "synthesis_kind")
    }
    return MetricResult(
        status="MEASURED",
        value=value,
        unit="cells",
        endpoint="generic",
        method="Yosys flattened generic synthesis",
        settings_sha256=hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest(),
        evidence=evidence,
    )


def _mapping_comparison(
    request: EvaluationRequest, candidate_report: dict[str, Any], evidence: ArtifactRef
) -> tuple[dict[str, MetricResult], PPAComparison | None]:
    """Compare mapped cell area only when method, library and tool version match."""
    candidate_metric = _mapped_area(candidate_report, request, evidence)
    key = "mapped_standard_cell_area_um2"
    candidate_metrics = {key: candidate_metric}
    ref = request.design_context.baseline_report
    try:
        baseline = BaselineReport.model_validate_json(Path(ref.path).read_bytes())
    except (OSError, ValueError):
        return candidate_metrics, None
    baseline_metric = _mapped_area(baseline.technology_mapping, request, ref)
    return candidate_metrics, PPAComparison(
        metrics={key: _compare_metrics(baseline_metric, candidate_metric)}
    )


def _verdict(
    request: EvaluationRequest,
    stages: dict[str, StageResult],
    formal: FormalResult,
    comparison: PPAComparison | None,
) -> str:
    """Rank correctness separately from optional PPA availability."""
    # An explicitly supplied, invalid physical report is never a valid reason
    # to promote a candidate, even when physical PPA was not a required gate.
    physical = stages.get("physical_ppa")
    if physical is not None and physical.status == "ERROR":
        return "ERROR"
    if physical is not None and physical.status == "FAIL":
        return "REJECTED"
    for name in request.policy.required_gates:
        if name == "formal_equivalence":
            status = formal.status
        else:
            stage = stages.get(name)
            status = stage.status if stage is not None else "NOT_RUN"
        if status == "FAIL":
            return "REJECTED"
        if status == "ERROR":
            return "ERROR"
        if status == "TIMEOUT":
            return "INCOMPLETE"
    if formal.status != "PROVED":
        return "UNVERIFIED"
    if any(
        stages.get(name, StageResult(status="NOT_RUN")).status != "PASS"
        for name in ("compilation", "functional_simulation")
    ):
        return "UNVERIFIED"
    all_required_pass = all(
        (
            formal.status == "PROVED"
            if name == "formal_equivalence"
            else stages.get(name, StageResult(status="NOT_RUN")).status == "PASS"
        )
        for name in request.policy.required_gates
    )
    if not all_required_pass:
        return "INCOMPLETE"
    comparable = comparison is not None and any(
        item.status == "COMPARABLE" for item in comparison.metrics.values()
    )
    if comparable:
        if not request.policy.require_physical_ppa_for_eligibility:
            return "ELIGIBLE"
        if any(
            item.status == "COMPARABLE"
            and item.candidate.endpoint in {"placed", "routed", "post_route", "post_layout"}
            for item in comparison.metrics.values()
        ):
            return "ELIGIBLE"
    return "VERIFIED"


class EvaluationEngine:
    """Execute one bounded candidate evaluation, preserving all stage evidence."""

    def __init__(
        self,
        *,
        adapter_factory: Callable[..., CandidateToolAdapter] = CandidateToolAdapter.from_request,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.adapter_factory = adapter_factory
        self.monotonic = monotonic

    def evaluate(
        self,
        request: EvaluationRequest,
        *,
        candidate_root: str | Path,
        testbench_top: str,
        success_marker: str,
        liberty: str | Path | None = None,
        physical_comparison: str | Path | None = None,
        physical_artifact_root: str | Path | None = None,
        physical_pins: str | Path | None = None,
    ) -> tuple[EvaluationResult, Path | None]:
        """Return an honest verdict and the report path, if inputs were valid."""
        started = self.monotonic()
        now = datetime.now(timezone.utc)
        stages: dict[str, StageResult] = {}
        formal = FormalResult(status="NOT_RUN")
        metrics = _empty_metrics()
        comparison: PPAComparison | None = None
        generic_cells: MetricComparison | None = None
        evidence: list[ArtifactRef] = []
        report_dir: Path | None = None
        try:
            adapter = self.adapter_factory(request, candidate_root=candidate_root)
        except (CandidateValidationError, OSError, ValueError, TypeError) as exc:
            stages["input_validation"] = StageResult(status="FAIL", reason=str(exc))
            return self._result(
                request,
                now,
                "INVALID_INPUT",
                stages,
                formal,
                metrics,
                comparison,
                evidence,
                str(exc),
            ), None

        root = Path(candidate_root).resolve(strict=True)
        report_dir = root / "evaluations" / request.evaluation_id
        report_dir.mkdir(parents=True, exist_ok=False)
        evidence_dir = report_dir / "evidence"
        evidence_dir.mkdir()
        oracle = _write_json(
            evidence_dir / "oracle.json",
            {
                "testbench_top": testbench_top,
                "success_marker": success_marker,
                "testbench_hashes": [ref.sha256 for ref in request.design_context.testbenches],
            },
        )
        evidence.append(oracle)
        stages["input_validation"] = StageResult(status="PASS", artifacts=(oracle,))

        enabled = set(request.policy.enabled_stages)
        ordered = [name for name in STAGE_ORDER if name in enabled]
        ordered.extend(sorted(enabled - set(STAGE_ORDER) - {"input_validation"}))
        stop_after: str | None = None
        reason: str | None = None
        for name in ordered:
            if stop_after is not None:
                stages[name] = StageResult(status="NOT_RUN", reason=f"Stopped after {stop_after}")
                continue
            remaining = request.policy.total_timeout_seconds - (self.monotonic() - started)
            if remaining <= 0:
                stages[name] = StageResult(
                    status="TIMEOUT", reason="Total evaluation budget exhausted"
                )
                stop_after = name
                reason = "Total evaluation budget exhausted"
                continue
            timeout = min(
                request.policy.stage_timeouts_seconds.get(name, DEFAULT_TIMEOUTS.get(name, 120)),
                remaining,
            )

            if (
                request.policy.synthesize_after_unproved
                and formal.status != "PROVED"
                and name
                in {
                    "technology_mapping",
                    "physical_ppa",
                }
            ):
                stages[name] = StageResult(
                    status="NOT_RUN", reason="Candidate is not formally proved"
                )
                continue

            if name == "physical_ppa":
                supplied = (
                    physical_comparison,
                    physical_artifact_root,
                    physical_pins,
                )
                if all(value is None for value in supplied):
                    stages[name] = StageResult(
                        status="NOT_RUN",
                        reason="No downloaded paired-ORFS physical evidence supplied",
                    )
                elif any(value is None for value in supplied):
                    stages[name] = StageResult(
                        status="ERROR",
                        reason="Physical PPA requires comparison, artifact root and pinned TOML",
                    )
                elif (
                    formal.status != "PROVED"
                    or stages.get("compilation", StageResult(status="NOT_RUN")).status != "PASS"
                    or stages.get("functional_simulation", StageResult(status="NOT_RUN")).status
                    != "PASS"
                ):
                    stages[name] = StageResult(
                        status="NOT_RUN",
                        reason=(
                            "Physical PPA cannot be used without independent local proof "
                            "and simulation"
                        ),
                    )
                else:
                    try:
                        physical_stage, physical_metrics, physical_comparison_result, refs = (
                            ingest_paired_ppa(
                                request,
                                comparison_path=physical_comparison,
                                artifact_root=physical_artifact_root,
                                pins_path=physical_pins,
                                testbench_top=testbench_top,
                                success_marker=success_marker,
                            )
                        )
                        snapshot = _write_json(
                            evidence_dir / "physical_ppa_ingestion.json",
                            {
                                "status": physical_stage.status,
                                "source_evidence": [ref.model_dump(mode="json") for ref in refs],
                                "metrics": {
                                    key: value.model_dump(mode="json")
                                    for key, value in physical_metrics.items()
                                },
                                "comparison": (
                                    physical_comparison_result.model_dump(mode="json")
                                    if physical_comparison_result is not None
                                    else None
                                ),
                            },
                        )
                        evidence.extend((snapshot, *refs))
                        stages[name] = physical_stage.model_copy(
                            update={"artifacts": (snapshot, *physical_stage.artifacts)}
                        )
                        metrics.update(physical_metrics)
                        if physical_comparison_result is not None:
                            combined = dict(comparison.metrics) if comparison is not None else {}
                            combined.update(physical_comparison_result.metrics)
                            comparison = PPAComparison(metrics=combined)
                    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
                        stages[name] = StageResult(
                            status="ERROR",
                            reason=f"Rejected physical evidence: {type(exc).__name__}: {exc}",
                        )
                if stages[name].status != "PASS" and request.policy.stop_on_first_failure:
                    stop_after = name
                    reason = f"Evaluation stopped after {name}: {stages[name].status}"
                continue
            if name not in DEFAULT_TIMEOUTS:
                stages[name] = StageResult(
                    status="NOT_RUN", reason="Evaluation stage has no configured tool adapter"
                )
                continue
            try:
                if name == "compilation":
                    raw = adapter.run_compilation(log_dir=evidence_dir, timeout=timeout)
                elif name == "functional_simulation":
                    raw = adapter.run_simulation(
                        testbench_top=testbench_top,
                        success_marker=success_marker,
                        log_dir=evidence_dir,
                        timeout=timeout,
                    )
                elif name == "formal_equivalence":
                    raw = adapter.run_formal(log_dir=evidence_dir, timeout=timeout)
                elif name == "generic_synthesis":
                    raw = adapter.run_generic_synthesis(log_dir=evidence_dir, timeout=timeout)
                else:
                    if liberty is None:
                        stages[name] = StageResult(
                            status="NOT_RUN", reason="No Liberty library was supplied"
                        )
                        continue
                    raw = adapter.run_mapped_synthesis(
                        liberty=liberty, log_dir=evidence_dir, timeout=timeout
                    )
                raw_ref = _write_json(evidence_dir / f"{name}.json", raw)
                evidence.append(raw_ref)
                result = _stage_result(raw, raw_ref, root)
                if name == "formal_equivalence":
                    formal = _formal_result(raw, result)
                    normalized = "PASS" if formal.status == "PROVED" else formal.status
                    stages[name] = result.model_copy(update={"status": normalized})
                else:
                    stages[name] = result
                if name == "generic_synthesis":
                    ref = request.design_context.baseline_report
                    try:
                        baseline_raw = BaselineReport.model_validate_json(
                            Path(ref.path).read_bytes()
                        ).generic_synthesis
                    except (OSError, ValueError):
                        baseline_raw = {}
                    generic_cells = _compare_metrics(
                        _generic_cell_count(baseline_raw, ref),
                        _generic_cell_count(raw, raw_ref),
                    )
                if name == "technology_mapping":
                    mapped_metrics, comparison = _mapping_comparison(request, raw, raw_ref)
                    metrics.update(mapped_metrics)
            except Exception as exc:
                stages[name] = StageResult(status="ERROR", reason=f"{type(exc).__name__}: {exc}")
                if name == "formal_equivalence":
                    formal = FormalResult(status="ERROR", reason=str(exc))

            if (
                stages[name].status != "PASS"
                and request.policy.stop_on_first_failure
                and not (name == "formal_equivalence" and request.policy.synthesize_after_unproved)
            ):
                stop_after = name
                reason = f"Evaluation stopped after {name}: {stages[name].status}"

        status = _verdict(request, stages, formal, comparison)
        result = self._result(
            request,
            now,
            status,
            stages,
            formal,
            metrics,
            comparison,
            evidence,
            reason,
            generic_cells,
        )
        report_path = report_dir / "evaluation.json"
        _write_json(report_path, result.model_dump(mode="json"))
        return result, report_path

    @staticmethod
    def _result(
        request: EvaluationRequest,
        created_at: datetime,
        status: str,
        stages: dict[str, StageResult],
        formal: FormalResult,
        metrics: dict[str, MetricResult],
        comparison: PPAComparison | None,
        evidence: list[ArtifactRef],
        reason: str | None,
        generic_cells: MetricComparison | None = None,
    ) -> EvaluationResult:
        return EvaluationResult(
            request=request,
            evaluation_id=request.evaluation_id,
            campaign_id=request.campaign_id,
            attempt_id=request.attempt_id,
            candidate_id=request.candidate.candidate_id,
            design_id=request.design_context.design_id,
            created_at_utc=created_at,
            overall_status=status,
            stages=stages,
            formal_equivalence=formal,
            metrics=metrics,
            ppa_comparison=comparison,
            generic_cell_count=generic_cells,
            evidence=tuple(evidence),
            reason=reason,
        )
