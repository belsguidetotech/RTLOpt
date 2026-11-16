"""Conservative, deterministic next-hypothesis guidance from *verified* physical PPA.

This module NEVER classifies a candidate or decides correctness. The caller must
first use the existing formal-gated physical selector. Its output is advice for
another Designer attempt, not an optimization verdict or a search-space oracle.
"""

from __future__ import annotations

import math
from typing import Mapping

_METRICS = (
    ("final_stdcell_area_um2", "standard-cell area"),
    ("setup_wns_ns", "setup timing"),
    ("hold_wns_ns", "hold timing"),
    ("estimated_fmax_mhz", "estimated maximum frequency"),
    ("estimated_power_mw", "default-activity estimated power"),
)


def feedback_strategy(
    selection_status: str,
    improvements_pct: Mapping[str, float],
    *,
    prior_hypothesis: str = "",
) -> str:
    """Provide bounded, non-numeric prescriptive *hypotheses*, not gain claims.

    Improvements must be directional percentages supplied by the verified
    `classify_physical_evaluation` result. Do not call for incomplete, ineligible,
    or unverified EDA outcomes.
    """
    if selection_status not in {"NO_GAIN", "TRADEOFF", "IMPROVEMENT"}:
        return ""
    if not all(
        isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)
        for value in improvements_pct.values()
    ):
        return ""

    if selection_status == "NO_GAIN":
        recommendation = (
            "The mapped routed results are unchanged. Avoid a cosmetic rewrite or "
            "repeating the same structural idea. Form ONE different, testable hardware "
            "hypothesis (such as operator sharing, mux-depth reduction, state encoding, "
            "operand-width reduction only when proven safe, or arithmetic restructuring). "
            "First inspect whether the synthesis structure would actually change."
        )
    elif selection_status == "TRADEOFF":
        regressions = [label for key, label in _METRICS if improvements_pct.get(key, 0.0) < -1e-9]
        dimension = ", ".join(regressions) if regressions else "one or more PPA metrics"
        recommendation = (
            f"The routed candidate regressed {dimension}. Prioritize removing that "
            "regression with a different hardware structure while retaining any validated "
            "benefit. Never auto-promote this tradeoff as a non-regressing improvement."
        )
    else:
        recommendation = (
            "This candidate has a formally eligible, non-regressing routed improvement. "
            "Preserve its measured structure as a comparison point; any additional "
            "change must be independently proven and measured under identical settings."
        )

    # Do not inject the previous model's freeform text into this deterministic policy.
    # The Designer already receives the previous hypothesis as separate evidence.
    _ = prior_hypothesis
    return "PPA_STRATEGY_V1: " + recommendation
