"""Evidence-backed measured outcomes and bounded cumulative search context.

Never use an LLM recommendation as a metric or change the golden reference.
"""

import json
import math

from agents.correctness_guidance import next_attempt_guidance


def _vector(entry, directions):
    metrics = entry["report"]["metrics"]
    return {name: directions[name] * item["candidate"] for name, item in metrics.items()}


def _baseline_vector(entry, directions):
    return {
        name: directions[name] * item["baseline"]
        for name, item in entry["report"]["metrics"].items()
    }


def _equal(a, b):
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def _dominates(a, b):
    if set(a) != set(b):
        raise ValueError("Cannot compare different physical metric profiles")
    return all(a[k] > b[k] or _equal(a[k], b[k]) for k in a) and any(
        a[k] > b[k] and not _equal(a[k], b[k]) for k in a
    )


def summarize_measurements(entries, directions):
    """Use validated paired reports only; report tradeoffs independently of promotion."""
    if not entries:
        return {
            "verdict": "NOT_MEASURED",
            "improved_ids": [],
            "frontier_ids": [],
            "equal_metric_vectors": [],
            "candidate_verdicts": {},
        }
    first = entries[0]["report"]
    baseline = _baseline_vector(entries[0], directions)
    vectors = {}
    verdicts = {}
    duplicates = []
    unique = []
    for item in entries:
        cid = item["candidate_id"]
        report = item["report"]
        if (
            cid in vectors
            or report["settings_sha256"] != first["settings_sha256"]
            or set(report["metrics"]) != set(baseline)
            or any(
                not _equal(value, baseline[name])
                for name, value in _baseline_vector(item, directions).items()
            )
        ):
            raise ValueError("Incomparable or duplicate physical campaign measurement")
        vector = _vector(item, directions)
        if not all(math.isfinite(x) for x in (*baseline.values(), *vector.values())):
            raise ValueError("Nonfinite PPA metric")
        better = any(vector[k] > baseline[k] and not _equal(vector[k], baseline[k]) for k in vector)
        worse = any(vector[k] < baseline[k] and not _equal(vector[k], baseline[k]) for k in vector)
        verdicts[cid] = (
            "TRADEOFF"
            if better and worse
            else "IMPROVEMENT"
            if better
            else "REGRESSION"
            if worse
            else "NO_GAIN"
        )
        vectors[cid] = vector
        match = next(
            (
                other
                for other in unique
                if all(_equal(vector[k], vectors[other][k]) for k in vector)
            ),
            None,
        )
        if match:
            duplicates.append({"candidate_id": cid, "same_metrics_as": match})
        else:
            unique.append(cid)
    # Include the golden reference in dominance comparisons. A useful tradeoff
    # may be explored without granting it correctness or promotion authority.
    frontier = [
        cid
        for cid in unique
        if verdicts[cid] in {"TRADEOFF", "IMPROVEMENT"}
        and not any(_dominates(vectors[other], vectors[cid]) for other in unique if other != cid)
    ]
    improved = [cid for cid in frontier if verdicts[cid] == "IMPROVEMENT"]
    verdict = next(
        v for v in ("IMPROVEMENT", "TRADEOFF", "NO_GAIN", "REGRESSION") if v in verdicts.values()
    )
    return {
        "verdict": verdict,
        "improved_ids": improved,
        "frontier_ids": frontier,
        "equal_metric_vectors": duplicates,
        "candidate_verdicts": verdicts,
    }


def experience_bundle(
    history,
    measured,
    directions,
    *,
    parent_policy,
    max_chars,
    historical_experience=(),
    behavioral_contract=None,
):
    """Build bounded, explicit context; latest attempt and selected parent never truncated.

    History is in ledger order, contains only hash-checked completed reflections,
    and is supplied by the orchestrator. Prior code is data, not instructions.
    """
    if parent_policy not in {"golden", "pareto"}:
        raise ValueError("Unknown optimization parent policy")
    if not 4096 <= max_chars <= 1_000_000:
        raise ValueError("Experience character budget must be 4096..1000000")
    summary = summarize_measurements(measured, directions)
    by_id = {item["candidate_id"]: item for item in history}
    parent_id = (
        summary["frontier_ids"][-1]
        if parent_policy == "pareto" and summary["frontier_ids"]
        else None
    )
    if parent_id is not None and parent_id not in by_id:
        raise ValueError("Measured parent lacks hash-checked history")
    parent = by_id[parent_id] if parent_id else None
    if parent is not None and (
        parent.get("evaluation_status") not in {"VERIFIED", "ELIGIBLE"}
        or parent.get("formal_status") != "PROVED"
    ):
        raise ValueError("Optimization parent lacks verified correctness")
    latest = history[-1] if history else None
    bundle = {
        "schema": "rtlrecipe.optimization_context.v1",
        "parent_policy": parent_policy,
        "selected_parent": parent if parent else {"candidate_id": None, "kind": "GOLDEN"},
        "latest_attempt": latest,
        "measured_summary": summary,
        "history": [],
        "omitted_history_count": len(history),
        "historical_experience_advisory_only": [],
        "omitted_historical_count": len(historical_experience),
    }

    if behavioral_contract is not None:
        behavioral_contract.validate_current()
        bundle["behavioral_contract"] = behavioral_contract.model_dump(mode="json")
        bundle["behavioral_contract_sha256"] = behavioral_contract.sha256
        bundle["next_attempt"] = next_attempt_guidance(latest)

    def serialize():
        return json.dumps(
            bundle, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )

    if len(serialize()) > max_chars:
        raise ValueError(
            "Required parent/latest evidence exceeds experience budget; increase --experience-chars"
        )
    # Keep newest older attempts first; preserve full records for selected items.
    for item in reversed(history):
        compact = {k: v for k, v in item.items() if k != "rtl"}
        bundle["history"].append(compact)
        bundle["omitted_history_count"] -= 1
        if len(serialize()) > max_chars:
            bundle["history"].pop()
            bundle["omitted_history_count"] += 1
            break
    for item in reversed(historical_experience):
        bundle["historical_experience_advisory_only"].append(item)
        bundle["omitted_historical_count"] -= 1
        if len(serialize()) > max_chars:
            bundle["historical_experience_advisory_only"].pop()
            bundle["omitted_historical_count"] += 1
            break
    return serialize()
