"""Policy-free physical PPA selection: formal eligibility is NOT optimization gain.

Only non-regressing candidates with every required routed metric comparable can
enter the conservative Pareto front. No weights or arbitrary scalar score.
"""

from dataclasses import dataclass
from math import isclose
from typing import Any, Literal

from agents.schemas import EvaluationResult

PHYSICAL_DIRECTIONS = {
    "final_stdcell_area_um2": -1,
    "setup_wns_ns": 1,
    "hold_wns_ns": 1,
    "estimated_fmax_mhz": 1,
    # The paired ORFS comparison key is estimated_power_mw. EvaluationResult.metrics
    # separately exposes the same candidate value as power_mw; these namespaces
    # must not be confused when comparing baseline vs candidate.
    "estimated_power_mw": -1,
}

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
    """Classify improvement only after independent correctness and routed PPA passed."""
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
    values: dict[str, float] = {}
    improvements: dict[str, float] = {}
    settings: set[str] = set()
    better = worse = False
    for name, direction in PHYSICAL_DIRECTIONS.items():
        comparison = comparisons.get(name)
        if (
            comparison is None
            or comparison.status != "COMPARABLE"
            or comparison.baseline.value is None
            or comparison.candidate.value is None
            or comparison.baseline.endpoint != "post_route"
            or comparison.candidate.endpoint != "post_route"
            or comparison.candidate.settings_sha256 is None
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
        # Positive means an improvement, for both higher- and lower-is-better metrics.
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
    """Check conservative Pareto dominance under identical physical settings."""
    if first.get("settings_sha256") != second.get("settings_sha256"):
        return False
    x = first.get("candidate_values")
    y = second.get("candidate_values")
    if not isinstance(x, dict) or not isinstance(y, dict):
        return False
    strictly = False
    for name, direction in PHYSICAL_DIRECTIONS.items():
        a, b = x.get(name), y.get(name)
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            return False
        if isclose(a, b, rel_tol=1e-9, abs_tol=1e-12):
            continue
        if direction * (a - b) < 0:
            return False
        strictly = True
    return strictly


def pareto_front(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deterministic nondominated set; tied vectors remain ties, not a false winner."""
    improved = [entry for entry in entries if entry["selection"]["status"] == "IMPROVEMENT"]
    return [
        entry
        for entry in improved
        if not any(
            other is not entry and dominates(other["selection"], entry["selection"])
            for other in improved
        )
    ]
