"""Strict Pareto selection under an allowlisted routed metric contract.

MAC/Counter12 retain their historical five-metric rule. Pure combinational
circuits use area, constrained setup WNS and default-activity estimated power.
Only formally eligible, fully comparable, non-regressing candidates can win.
"""

from dataclasses import dataclass
from math import isclose, isfinite
from typing import Any, Literal

from agents.schemas import EvaluationResult
from rtlbaseline.backends.physical_profiles import PHYSICAL_DIRECTIONS, directions_for_keys

SelectionStatus = Literal["INELIGIBLE", "INCOMPLETE", "NO_GAIN", "TRADEOFF", "IMPROVEMENT"]


@dataclass(frozen=True)
class PhysicalSelection:
    status: SelectionStatus
    reason: str
    candidate_values: dict[str, float]
    improvements_pct: dict[str, float]
    settings_sha256: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "candidate_values": self.candidate_values,
            "improvements_pct": self.improvements_pct,
            "settings_sha256": self.settings_sha256,
        }


def classify_physical_evaluation(result: EvaluationResult) -> PhysicalSelection:
    """Do not confuse formal success with proven physical optimization."""
    if (
        result.overall_status != "ELIGIBLE"
        or result.formal_equivalence.status != "PROVED"
        or result.stages.get("physical_ppa") is None
        or result.stages["physical_ppa"].status != "PASS"
        or not result.request.policy.require_physical_ppa_for_eligibility
    ):
        return PhysicalSelection(
            "INELIGIBLE", "Formal-gated physical eligibility not established", {}, {}, None
        )
    comparisons = result.ppa_comparison.metrics if result.ppa_comparison else {}
    physical_keys = {name for name in comparisons if name in PHYSICAL_DIRECTIONS}
    directions = directions_for_keys(physical_keys)
    if directions is None:
        return PhysicalSelection(
            "INCOMPLETE", "Unrecognized or incomplete physical metric profile", {}, {}, None
        )
    values: dict[str, float] = {}
    improvements: dict[str, float] = {}
    settings: set[str] = set()
    better = worse = False
    for name, direction in directions.items():
        comparison = comparisons.get(name)
        if (
            comparison is None
            or comparison.status != "COMPARABLE"
            or comparison.baseline.value is None
            or comparison.candidate.value is None
            or comparison.baseline.endpoint != "post_route"
            or comparison.candidate.endpoint != "post_route"
            or comparison.candidate.settings_sha256 is None
            or comparison.baseline.settings_sha256 != comparison.candidate.settings_sha256
            or not all(isfinite(v) for v in (comparison.baseline.value, comparison.candidate.value))
        ):
            return PhysicalSelection(
                "INCOMPLETE", f"Missing comparable post-route metric: {name}", {}, {}, None
            )
        before = comparison.baseline.value
        after = comparison.candidate.value
        settings.add(comparison.candidate.settings_sha256)
        values[name] = after
        delta = direction * (after - before)
        tolerance = max(1e-12, 1e-9 * max(abs(before), abs(after)))
        better |= delta > tolerance
        worse |= delta < -tolerance
        improvements[name] = (100.0 * delta / abs(before)) if before else 0.0
    if len(settings) != 1:
        return PhysicalSelection(
            "INCOMPLETE", "Physical metrics use different settings", {}, {}, None
        )
    settings_hash = next(iter(settings))
    if worse:
        return PhysicalSelection(
            "TRADEOFF",
            "At least one routed PPA metric regressed; never auto-promote",
            values,
            improvements,
            settings_hash,
        )
    if not better:
        return PhysicalSelection(
            "NO_GAIN", "Eligible but no routed PPA improvement", values, improvements, settings_hash
        )
    return PhysicalSelection(
        "IMPROVEMENT",
        "Strict improvement without regression across all required routed metrics",
        values,
        improvements,
        settings_hash,
    )


def dominates(first: dict[str, Any], second: dict[str, Any]) -> bool:
    """Do not compare unlike timing profiles or settings."""
    if first.get("settings_sha256") != second.get("settings_sha256"):
        return False
    x = first.get("candidate_values")
    y = second.get("candidate_values")
    if not isinstance(x, dict) or not isinstance(y, dict) or set(x) != set(y):
        return False
    directions = directions_for_keys(set(x))
    if directions is None:
        return False
    strictly = False
    for name, direction in directions.items():
        a, b = x.get(name), y.get(name)
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            return False
        if not isfinite(a) or not isfinite(b):
            return False
        if isclose(a, b, rel_tol=1e-9, abs_tol=1e-12):
            continue
        if direction * (a - b) < 0:
            return False
        strictly = True
    return strictly


def pareto_front(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    improved = [entry for entry in entries if entry["selection"]["status"] == "IMPROVEMENT"]
    return [
        entry
        for entry in improved
        if not any(
            other is not entry and dominates(other["selection"], entry["selection"])
            for other in improved
        )
    ]


def classify_worker_result(result: dict[str, Any]) -> dict[str, Any]:
    """Classify worker-validated metrics without claiming independent eligibility."""
    from scripts.physical.ppa_report import validate

    validate(result, {})
    if result.get("qualification_only"):
        raise ValueError(
            "F09 identity qualification cannot enter autonomous optimization selection"
        )
    metrics = result["metrics"]
    directions = directions_for_keys(set(metrics))
    if directions is None:
        raise ValueError("Unrecognized physical metric profile")
    labels, improvements = {}, {}
    for name, direction in directions.items():
        metric = metrics[name]
        base, cand = metric["baseline"], metric["candidate"]
        delta = direction * (cand - base)
        tol = max(1e-12, 1e-9 * max(abs(base), abs(cand)))
        labels[name] = "IMPROVED" if delta > tol else "REGRESSED" if delta < -tol else "UNCHANGED"
        improvements[name] = 100 * delta / abs(base) if base else None
    better = "IMPROVED" in labels.values()
    worse = "REGRESSED" in labels.values()
    status = (
        "TRADEOFF"
        if better and worse
        else "IMPROVEMENT"
        if better
        else "REGRESSION"
        if worse
        else "NO_GAIN"
    )
    return {
        "status": status,
        "metric_verdicts": labels,
        "improvement_pct": improvements,
        "evidence_level": result["evidence_level"],
        "promotion_eligible": False,
    }
