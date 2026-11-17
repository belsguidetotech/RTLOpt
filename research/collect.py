"""Immutable, fail-closed RTLOpt evaluation-to-research-record adapter.

Usage: python -m research.collect --evaluation ... --comparison ...
       --split pilot --method full-loop --trial-id pilot-001 --output ...

This does NOT rerun EDA. The original verified evaluation retains authority.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from agents.physical_selection import PHYSICAL_DIRECTIONS, classify_physical_evaluation
from agents.schemas import CandidateProposal, EvaluationResult


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_object(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return obj


def _verify_file(ref: Any) -> None:
    path = Path(ref.path)
    if not path.is_file() or digest(path) != ref.sha256:
        raise ValueError(f"Missing or altered artifact referenced by evaluation: {path}")


def collect(
    *,
    evaluation: Path,
    trial_id: str,
    split: str,
    method: str,
    comparison: Path | None = None,
    inference_calls: Path | None = None,
    run_metadata: Path | None = None,
) -> dict[str, Any]:
    """Build a self-contained data row without upgrading unsupported claims."""
    if split not in {"pilot", "train", "dev", "test"}:
        raise ValueError("Split must be explicitly pilot/train/dev/test")
    if not trial_id.strip() or not method.strip() or any(c in trial_id for c in "/\\\n"):
        raise ValueError("Provide an explicit nonempty trial ID and method")
    ev = EvaluationResult.model_validate_json(evaluation.read_text(encoding="utf-8"))
    req = ev.request
    candidate = req.candidate
    _verify_file(candidate.rtl_files[0])
    for artifact in candidate.rtl_files[1:]:
        _verify_file(artifact)
    _verify_file(req.design_context.manifest)
    _verify_file(req.design_context.baseline_report)
    for artifact in (*req.design_context.golden_rtl_files, *req.design_context.testbenches):
        _verify_file(artifact)
    for artifact in (
        req.design_context.specification,
        req.design_context.constraints,
        req.design_context.workload,
    ):
        if artifact is not None:
            _verify_file(artifact)

    if candidate.proposal is None:
        raise ValueError("Research collection requires an original Designer proposal")
    _verify_file(candidate.proposal)
    proposal = CandidateProposal.model_validate_json(
        Path(candidate.proposal.path).read_text(encoding="utf-8")
    )
    if proposal.candidate_id != ev.candidate_id:
        raise ValueError("Candidate ID differs between proposal and evaluation")
    if len(candidate.rtl_files) != 1 or proposal.candidate_sha256 != candidate.rtl_files[0].sha256:
        raise ValueError("Proposal RTL differs from evaluated RTL")
    if proposal.baseline_report_sha256 != req.design_context.baseline_report.sha256:
        raise ValueError("Proposal baseline differs from frozen evaluation baseline")

    physical_stage = ev.stages.get("physical_ppa")
    physical_pass = physical_stage is not None and physical_stage.status == "PASS"
    formal_pass = ev.formal_equivalence.status == "PROVED"
    physical_run_id = None
    comparison_hash = None
    power_basis = "UNKNOWN"
    physical_selection = "NOT_EVALUATED"
    comparable_metrics: dict[str, dict[str, Any]] = {}
    if ev.ppa_comparison is not None:
        for name, value in sorted(ev.ppa_comparison.metrics.items()):
            if value.status != "COMPARABLE":
                continue
            comparable_metrics[name] = {
                "endpoint": value.candidate.endpoint,
                "unit": value.candidate.unit,
                "method": value.candidate.method,
                "settings_sha256": value.candidate.settings_sha256,
                "baseline": value.baseline.value,
                "candidate": value.candidate.value,
                "candidate_minus_baseline": value.absolute_change,
                "relative_change_pct": value.relative_change_pct,
            }
    if physical_pass:
        if comparison is None:
            raise ValueError("Physical PASS requires the original paired comparison.json")
        physical = load_object(comparison)
        if physical.get("status") != "PASS":
            raise ValueError("Original paired physical comparison was not PASS")
        physical_run_id = str(physical.get("run_id") or "")
        if not physical_run_id.isdecimal():
            raise ValueError("Missing immutable GitHub physical run ID")
        if physical.get("candidate_rtl_sha256") != candidate.rtl_files[0].sha256:
            raise ValueError("Physical comparison candidate hash differs from evaluation")
        if physical.get("golden_rtl_sha256") != req.design_context.golden_rtl_files[0].sha256:
            raise ValueError("Physical comparison golden hash differs from evaluation")
        if not ev.request.policy.require_physical_ppa_for_eligibility:
            raise ValueError("Physical research record lacks required physical-eligibility policy")
        physical_selection = classify_physical_evaluation(ev).status
        if physical_selection in {"INELIGIBLE", "INCOMPLETE"}:
            raise ValueError("Physical evidence does not support a complete classification")
        physical_metrics = physical.get("metrics")
        if not isinstance(physical_metrics, dict) or not set(PHYSICAL_DIRECTIONS).issubset(
            physical_metrics
        ):
            raise ValueError("Incomplete original paired physical PPA metrics")
        if any(
            physical_metrics[name].get("status") != "COMPARABLE" for name in PHYSICAL_DIRECTIONS
        ):
            raise ValueError("Original paired physical metric is not comparable")
        if physical.get("energy", {}).get("status") not in {None, "NOT_MEASURED"}:
            raise ValueError("Physical run claimed unsupported energy evidence")
        power = physical.get("physical_evidence", {}).get("candidate", {}).get("power", {})
        if power.get("activity_annotated") is False and power.get("status") == "ESTIMATED":
            power_basis = "DEFAULT_ACTIVITY_ESTIMATE"
        elif power.get("activity_annotated") is True:
            power_basis = "ANNOTATED_ACTIVITY_ESTIMATE"
        for name, physical_metric in physical_metrics.items():
            if physical_metric.get("status") != "COMPARABLE":
                continue
            actual = comparable_metrics.get(name)
            if actual is None or actual["endpoint"] != "post_route":
                raise ValueError(f"No matching post-route evaluation metric for {name}")
            if actual["settings_sha256"] != physical_metric.get("settings_sha256"):
                raise ValueError(f"Changed physical settings: {name}")
            for label in ("baseline", "candidate"):
                if not isinstance(actual[label], (int, float)) or not isinstance(
                    physical_metric.get(label), (int, float)
                ):
                    raise ValueError(f"Missing numeric physical evidence: {name}")
                delta = abs(actual[label] - physical_metric[label])
                if delta > max(1e-10, abs(actual[label]) * 1e-9):
                    raise ValueError(f"Physical/evaluation metric mismatch: {name}")
        comparison_hash = digest(comparison)
        source_refs = (*ev.evidence, *physical_stage.artifacts)
        if not any(
            ref.sha256 == comparison_hash and Path(ref.path).resolve() == comparison.resolve()
            for ref in source_refs
        ):
            raise ValueError("Evaluation does not bind the original physical comparison hash")
    elif comparison is not None:
        raise ValueError("Cannot associate a physical comparison with an unpassed physical stage")

    inference_provenance = "UNAVAILABLE"
    inference_hash = None
    inference_summary: dict[str, Any] = {}
    if inference_calls is not None:
        inf = load_object(inference_calls)
        if (
            inf.get("candidate_id") != ev.candidate_id
            or inf.get("candidate_sha256") != candidate.rtl_files[0].sha256
        ):
            raise ValueError("Inference evidence differs from evaluated candidate")
        if inf.get("requested_model") != proposal.model:
            raise ValueError("Inference requested model differs from original proposal")
        if not inf.get("inference_complete") or len(inf.get("events", [])) < 2:
            raise ValueError("Incomplete inference provenance")
        inference_hash = digest(inference_calls)
        inference_provenance = "HASHED_CALL_EVENTS"
        usage_complete = all(
            isinstance(event.get("usage"), dict)
            and all(
                type(event["usage"].get(k)) is int and event["usage"][k] >= 0
                for k in ("prompt_tokens", "completion_tokens")
            )
            for event in inf["events"]
        )
        inference_summary = {
            "provider": inf.get("provider"),
            "endpoint": inf.get("endpoint"),
            "requested_model": inf.get("requested_model"),
            "responding_models": sorted(
                {
                    event.get("model_returned")
                    for event in inf["events"]
                    if isinstance(event.get("model_returned"), str)
                }
            ),
            "call_count": len(inf["events"]),
            "usage_complete": usage_complete,
            "prompt_tokens": (
                sum(e["usage"]["prompt_tokens"] for e in inf["events"]) if usage_complete else None
            ),
            "completion_tokens": (
                sum(e["usage"]["completion_tokens"] for e in inf["events"])
                if usage_complete
                else None
            ),
            "cost_usd": None,  # Usage is not a verified invoice.
        }
        if run_metadata is not None:
            md = load_object(run_metadata)
            if md.get("inference_calls_sha256") != inference_hash:
                raise ValueError("run_metadata does not bind inference_calls.json")
            if md.get("candidate_id") != ev.candidate_id:
                raise ValueError("run_metadata candidate ID mismatch")
    elif run_metadata is not None:
        raise ValueError("run_metadata cannot validate missing inference_calls.json")

    return {
        "schema_version": "1.0",
        "trial_id": trial_id,
        "split": split,
        "method": method,
        "design_id": ev.design_id,
        "candidate_id": ev.candidate_id,
        "candidate_sha256": candidate.rtl_files[0].sha256,
        "model_reported_by_proposal": proposal.model,
        "inference_provenance": inference_provenance,
        "inference_calls_sha256": inference_hash,
        "inference_summary": inference_summary,
        "evaluation_id": ev.evaluation_id,
        "evaluation_sha256": digest(evaluation),
        "formal_status": ev.formal_equivalence.status,
        "compilation_status": ev.stages.get("compilation").status
        if ev.stages.get("compilation")
        else "NOT_RUN",
        "simulation_status": (
            ev.stages.get("functional_simulation").status
            if ev.stages.get("functional_simulation")
            else "NOT_RUN"
        ),
        "physical_status": "PASS" if physical_pass else "NOT_RUN_OR_FAILED",
        "overall_status": ev.overall_status,
        "formal_pass": formal_pass,
        "physical_selection": physical_selection,
        "physical_run_id": physical_run_id,
        "comparison_sha256": comparison_hash,
        "ppa_metrics": comparable_metrics if physical_pass else {},
        "power_basis": power_basis,
        "energy_status": "NOT_MEASURED",  # Current ORFS comparison has no activity-based energy.
        "statistical_independence_note": (
            "A replay of the same physical run is not an independent trial."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluation", required=True, type=Path)
    parser.add_argument("--comparison", type=Path)
    parser.add_argument("--inference-calls", type=Path)
    parser.add_argument("--run-metadata", type=Path)
    parser.add_argument("--trial-id", required=True)
    parser.add_argument("--split", required=True, choices=("pilot", "train", "dev", "test"))
    parser.add_argument("--method", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    row = collect(
        evaluation=args.evaluation,
        trial_id=args.trial_id,
        split=args.split,
        method=args.method,
        comparison=args.comparison,
        inference_calls=args.inference_calls,
        run_metadata=args.run_metadata,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(row, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")
    print(json.dumps({"record": str(args.output), "selection": row["physical_selection"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
