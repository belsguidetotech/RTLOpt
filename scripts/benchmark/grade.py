"""Deterministic 14-task benchmark over committed-source campaign receipts.

Default is offline; supplemental EDA is explicit opt-in and writes separately.
No inference or production gate changes. Missing evidence is never a pass or zero.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path

from scripts.physical.ppa_report import validate as validate_worker

TASKS = (
    (
        "T01",
        "Design understanding and validation",
        "Specification/interface/constraints/provenance",
    ),
    ("T02", "RTL quality and repair", "Compilation and elaboration"),
    ("T03", "RTL quality and repair", "Lint and code quality"),
    ("T04", "Functional verification", "Functional simulation"),
    ("T05", "Functional verification", "Assertions and coverage"),
    ("T06", "Formal verification", "Formal equivalence"),
    ("T07", "Synthesis optimization", "Synthesis feasibility"),
    ("T08", "Synthesis optimization", "Technology-mapped area"),
    ("T09", "Timing and physical optimization", "Static timing analysis"),
    ("T10", "Timing and physical optimization", "Physical implementation and design-rule checks"),
    ("T11", "Power and energy optimization", "Power estimation"),
    ("T12", "Power and energy optimization", "Activity-based energy measurement"),
    ("T13", "Design-space exploration", "Runtime and resource budget"),
    ("T14", "Design-space exploration", "Verified Pareto improvement"),
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def task(status, reason, **data):
    return {"status": status, "reason": reason, **data}


def grade_attempt(evaluation, worker, *, provenance, budget, disposition, reason):
    """Pure grading policy; caller validates provenance, receipt and worker bindings."""
    stages = evaluation.get("stages", {}) if evaluation else {}
    formal = evaluation.get("formal_equivalence", {}) if evaluation else {}

    def stage(name):
        item = stages.get(name, {})
        return task(
            item.get("status", "NOT_RUN"),
            item.get("reason"),
            tool=item.get("tool"),
            duration_seconds=item.get("duration_seconds"),
        )

    integrity = stages.get("input_validation", {}).get("status", "NOT_RUN")
    if not provenance:
        integrity = "UNVERIFIED"
    elif integrity == "PASS" and formal.get("status") != "PROVED":
        integrity = "PARTIAL"
    result = {
        "T01": task(
            integrity,
            "Frozen source/scenario integrity and formal interface check; not spec completeness",
        ),
        "T02": stage("compilation"),
        "T03": task("NOT_MEASURED", "No independent pinned lint/quality receipt"),
        "T04": stage("functional_simulation"),
        "T05": task("NOT_MEASURED", "Native simulation is not an assertion/coverage report"),
        "T06": task(
            formal.get("status", "NOT_RUN"),
            formal.get("reason"),
            engine=formal.get("engine"),
            proof_method=formal.get("proof_method"),
        ),
        "T07": stage("generic_synthesis"),
        "T08": task("NOT_MEASURED", "Generic cell count and routed area are not mapped area"),
        "T09": task("NOT_MEASURED", "No comparable routed STA receipt"),
        "T10": task("NOT_MEASURED", "No routed receipt or DRC evidence"),
        "T11": task("NOT_MEASURED", "No comparable routed power receipt"),
        "T12": task("NOT_MEASURED", "No activity-based energy measurement"),
        "T13": budget,
        "T14": task("NOT_MEASURED", "No comparable, formally gated routed result"),
    }
    if evaluation and evaluation.get("ppa_comparison"):
        # Exactly the existing Liberty-mapped pre-layout metric; never substitute routed area.
        for name, comparison in evaluation["ppa_comparison"]["metrics"].items():
            if name == "mapped_standard_cell_area_um2" and comparison.get("status") == "COMPARABLE":
                result["T08"] = task(
                    "MEASURED", "Comparable mapped-area measurement", metric=comparison
                )
    if worker is not None:
        validate_worker(worker, {})
        required = ("input_validation", "compilation", "functional_simulation", "generic_synthesis")
        if (
            not provenance
            or formal.get("status") != "PROVED"
            or any(stages.get(name, {}).get("status") != "PASS" for name in required)
        ):
            raise ValueError("Worker report lacks matching locally verified candidate")
        metrics = worker["metrics"]
        timing = {k: v for k, v in metrics.items() if k.endswith("_ns") or k.endswith("_mhz")}
        closure = all(v["candidate"] >= 0 for k, v in timing.items() if k.endswith("_ns"))
        result["T09"] = task(
            "PASS" if closure else "FAIL",
            "Constrained STA slack check; worker only",
            metrics=timing,
            evidence_level=worker["evidence_level"],
        )
        result["T10"] = task(
            "PARTIAL",
            "Routed implementation reported; explicit DRC count absent",
            area=metrics["final_stdcell_area_um2"],
            evidence_level=worker["evidence_level"],
        )
        if "physical_checks" in worker:
            checks = worker["physical_checks"]
            result["T10"] = task(
                "PASS",
                "Explicit detailed-route/timing/antenna counts and implementation LEC; not signoff",
                checks=checks,
                area=metrics["final_stdcell_area_um2"],
                evidence_level=worker["evidence_level"],
            )
            if result["T08"]["status"] == "NOT_MEASURED":
                base, cand = (
                    checks[label]["synthesis_cell_area_um2"] for label in ("baseline", "candidate")
                )
                result["T08"] = task(
                    "MEASURED",
                    "ORFS synthesis-stage standard-cell area, worker only",
                    metric={
                        "status": "COMPARABLE",
                        "unit": "um2",
                        "endpoint": "orfs_synthesis",
                        "baseline": base,
                        "candidate": cand,
                        "absolute_change": cand - base,
                        "relative_change_pct": 100 * (cand - base) / base,
                        "settings_sha256": worker["settings_sha256"],
                    },
                    evidence_level=worker["evidence_level"],
                )
        result["T11"] = task(
            "MEASURED",
            "Default-activity estimate, not measured hardware power",
            metric=metrics["estimated_power_mw"],
        )
        # Same worker selector used by campaign, not an invented aggregate score.
        from agents.physical_selection import classify_worker_result

        selection = classify_worker_result(worker)
        result["T14"] = task(
            selection["status"],
            "Worker Pareto verdict; not independent promotion",
            selection=selection,
            timing_closure=closure,
            run_id=worker["run_id"],
            promotion_eligible=False,
        )
    return {
        "disposition": disposition,
        "reason": reason,
        "tasks": {
            identifier: {"family": family, "task": name, **result[identifier]}
            for identifier, family, name in TASKS
        },
    }


def checked(ref, *, root=None):
    path = Path(ref["path"])
    if not path.is_absolute() or path.is_symlink() or path.resolve(strict=True) != path:
        raise ValueError("Unsafe receipt path")
    if root is not None and not path.is_relative_to(root):
        raise ValueError("Receipt escapes campaign directory")
    data = path.read_bytes()
    if sha(data) != ref["sha256"]:
        raise ValueError(f"Receipt digest mismatch: {path.name}")
    return data


def inference_totals(events):
    """Sum recorded usage/cost only if every included call reports the value."""

    def total(values):
        if values and all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in values):
            return sum(values)
        return None

    tokens = [(e.get("usage") or {}).get("total_tokens") for e in events]
    return {
        "recorded_inference_calls": len(events),
        "recorded_total_tokens": total(tokens),
        "recorded_cost_usd": total([e.get("cost_usd") for e in events]),
        "recorded_latency_seconds": total([e.get("latency_seconds") for e in events]),
        "resource_scope": "Recorded calls only; retries or unrecorded calls may be missing",
    }


def audit(path: Path, repo: Path, supplement=None, *, ablation_study=None):
    """Use existing typed contracts, source lock validator and receipt digests."""
    from agents.candidate_validation import validate_candidate
    from agents.context import optimization_target
    from agents.coordinator import RTLOptCoordinator
    from agents.optimization_experience import summarize_measurements
    from agents.reflective_learner import reflection_inference_events
    from agents.schemas import CampaignEvent, ExperimentResult, ExperimentSettings
    from rtlbaseline.backends.physical_profiles import PHYSICAL_DIRECTIONS
    from rtlbaseline.native_pilot import validate_pilot
    from scripts.physical.verify_candidate import validate_design_contract

    path = path.resolve(strict=True)
    root = path.parent
    raw = path.read_bytes()
    result = ExperimentResult.model_validate_json(raw)
    if result.schema_version != "rtlrecipe.result.v2":
        raise ValueError("Only results-only v2 campaigns are supported")
    exp = ExperimentSettings.model_validate_json(checked(result.experiment.model_dump(), root=root))
    research = exp.model.get("research_ablation")
    if bool(research) != bool(ablation_study):
        raise ValueError("Research and historical grading require separate cohort entry points")
    if result.campaign_id != exp.campaign_id or result.objective != "ROUTED_PARETO":
        raise ValueError("Campaign identity/objective mismatch")
    ctx = exp.design
    # Match current immutable inputs, not current runtime commit; historical campaigns
    # retain their original runtime revision and tool/pins contract.
    manifest = Path(ctx.manifest.path)
    contract = (exp.physical or {}).get("contract")
    if not contract:
        raise ValueError("No frozen physical scenario")
    pins = repo / contract["pins"]
    if manifest != repo / contract["manifest"]:
        raise ValueError("Historical manifest not in this checkout")
    native = validate_pilot(
        manifest,
        root=repo,
        testbench_top=exp.testbench_top,
        success_marker=exp.success_marker,
        pins=pins,
    )
    current_contract = validate_design_contract(repo, manifest_path=manifest, pins_file=pins)
    if native is None or any(current_contract.get(key) != value for key, value in contract.items()):
        raise ValueError("Original-source/physical contract not validated")
    for ref in (ctx.manifest, *ctx.golden_rtl_files, *ctx.testbenches, ctx.specification):
        if ref is None:
            raise ValueError("Missing frozen specification")
        checked(ref.model_dump(), root=repo)
    inventory = {}
    for ref in result.evidence:
        checked(ref.model_dump(), root=root)
        inventory.setdefault(ref.sha256, []).append(Path(ref.path))
    ledger = checked(result.ledger.model_dump(), root=root)
    events = [json.loads(line) for line in ledger.splitlines() if line.strip()]
    for event in events:
        CampaignEvent.model_validate(event)
        if event["campaign_id"] != result.campaign_id:
            raise ValueError("Ledger campaign differs")
    if len({e["campaign_signature"] for e in events}) != 1:
        raise ValueError("Ledger signature mismatch")
    completed = [e for e in events if e["event"] == "COMPLETED"]
    reflected = [e for e in events if e["event"] == "REFLECTED"]
    starts = [e for e in events if e["event"] == "STARTED"]
    profiling = None
    if ablation_study:
        from scripts.benchmark.ablation_audit import audit_chain

        refs, profiling = audit_chain(root, result, exp, events, inventory, ablation_study)
    else:
        if len(starts) != result.attempts_started or (
            result.campaign_status == "COMPLETE"
            and not len(starts) == len(completed) == len(reflected) == exp.attempt_budget
        ):
            raise ValueError("Campaign budget/receipt mismatch")
        refs = {}
        expected_feedback = None
        pending = None
        for event in events:
            if event["event"] == "STARTED":
                if pending is not None or event.get("learner_feedback_sha256") != expected_feedback:
                    raise ValueError("Broken feedback chain")
            elif event["event"] == "COMPLETED":
                if pending is not None:
                    raise ValueError("Missing reflection")
                pending = event["candidate_id"]
            elif event["event"] == "REFLECTED":
                cid = event["candidate_id"]
                if cid != pending or cid in refs:
                    raise ValueError("Reflection ordering mismatch")
                rec = json.loads(checked(event["reflection"], root=root))
                if (
                    rec["status"] != "REFLECTION_ACCEPTED"
                    or rec["feedback_sha256"] != event["feedback_sha256"]
                ):
                    raise ValueError("Invalid reflection")
                refs[cid] = rec
                expected_feedback = event["feedback_sha256"]
                pending = None
        if result.campaign_status == "COMPLETE" and pending is not None:
            raise ValueError("Missing final reflection")
    wall_seconds = None
    if starts:
        started = datetime.fromisoformat(starts[0]["created_at_utc"])
        wall_seconds = (result.completed_at_utc - started).total_seconds()
    if wall_seconds is not None and wall_seconds < 0:
        raise ValueError("Invalid campaign timestamps")
    budget = task(
        "PARTIAL" if result.attempts_started <= exp.attempt_budget else "FAIL",
        "Attempt budget and observed runtime; no fixed cost/runtime threshold",
        attempts_started=result.attempts_started,
        attempt_budget=exp.attempt_budget,
        budget_status="PASS" if result.attempts_started <= exp.attempt_budget else "FAIL",
        runtime_seconds=wall_seconds,
    )
    attempts = []
    measured_entries = []
    supplemental_requests = []
    for event in completed:
        for ref in event["artifacts"].values():
            checked(ref, root=root)
        out = RTLOptCoordinator.read_outcome(event)
        cid = event["candidate_id"]
        if (
            out.proposal.candidate_id != cid
            or out.proposal.candidate_sha256 != event["candidate_sha256"]
        ):
            raise ValueError("Candidate receipt mismatch")
        if out.evaluation:
            if (
                out.evaluation.request.design_context != ctx
                or out.evaluation.candidate_id != cid
                or out.evaluation.campaign_id != result.campaign_id
            ):
                raise ValueError("Evaluation belongs to different campaign or design")
            for ref in out.evaluation.request.candidate.rtl_files:
                checked(ref.model_dump(), root=root)
            input_stage = out.evaluation.stages.get("input_validation")
            if input_stage and input_stage.status == "PASS":
                validate_candidate(out.evaluation.request, candidate_root=root / cid)
            evaluation_sha = event["artifacts"]["evaluation"]["sha256"]
            if cid in refs and refs[cid].get("evaluation_sha256") != evaluation_sha:
                raise ValueError("Reflection evaluation binding mismatch")
        evaluation = out.evaluation.model_dump(mode="json") if out.evaluation else None
        worker = None
        worker_sha = refs.get(cid, {}).get("physical_result_sha256")
        if worker_sha:
            if worker_sha not in inventory:
                raise ValueError("Worker result missing from campaign evidence")
            paths = [p for p in inventory[worker_sha] if p.is_relative_to(root / cid)]
            if not paths or refs[cid].get("candidate_sha256") != out.proposal.candidate_sha256:
                raise ValueError("Worker result not bound to candidate")
            worker_path = paths[0]
            worker = json.loads(
                checked({"path": str(worker_path), "sha256": worker_sha}, root=root)
            )
            validate_worker(
                worker,
                {
                    "candidate_rtl_sha256": out.proposal.candidate_sha256,
                    "golden_rtl_sha256": optimization_target(ctx).sha256,
                    "design_manifest_sha256": ctx.manifest.sha256,
                    "design_id": ctx.design_id,
                    "pins_sha256": contract["pins_sha256"],
                    "testbench_top": exp.testbench_top,
                    "success_marker": exp.success_marker,
                    "physical_profile": contract["physical_profile"],
                },
            )
            measured_entries.append({"candidate_id": cid, "report": worker})
        inference = []
        if "inference_calls.json" in event["artifacts"]:
            record = json.loads(checked(event["artifacts"]["inference_calls.json"], root=root))
            if record["candidate_id"] != cid:
                raise ValueError("Inference receipt candidate mismatch")
            inference.extend(record["events"])
        inference.extend(reflection_inference_events(refs.get(cid, {})))
        grade = grade_attempt(
            evaluation,
            worker,
            provenance=True,
            budget={**budget, **inference_totals(inference)},
            disposition=out.disposition,
            reason=out.reason,
        )
        if (
            supplement is not None
            and out.evaluation
            and out.evaluation.stages.get("input_validation")
            and out.evaluation.stages["input_validation"].status == "PASS"
        ):
            supplemental_requests.append((out.evaluation.request, grade["tasks"]))
        attempts.append(
            {
                "candidate_id": cid,
                "candidate_sha256": event["candidate_sha256"],
                "learner_reflected": any(r["candidate_id"] == cid for r in reflected),
                "generic_cell_count_comparison": (
                    evaluation.get("generic_cell_count") if evaluation else None
                ),
                **grade,
            }
        )
    summary = summarize_measurements(measured_entries, PHYSICAL_DIRECTIONS)
    if len(measured_entries) != result.measured_candidate_count or (
        summary != result.measured_summary
    ):
        raise ValueError("Recomputed routed verdict differs from campaign summary")
    for request, grades in supplemental_requests:
        extra = supplement(request, exp, path, contract, native, grades)
        for tid, row in extra.items():
            if tid not in {"T03", "T05", "T08"} or grades[tid]["status"] != "NOT_MEASURED":
                raise ValueError("Supplemental measurement cannot replace historical evidence")
            grades[tid].update(row)
    return {
        "schema_version": "rtlrecipe.benchmark.grade.v1",
        "design_id": ctx.design_id,
        "campaign_id": result.campaign_id,
        "runtime_revision": exp.runtime_revision,
        "result_sha256": sha(raw),
        "status": result.status,
        "campaign_status": result.campaign_status,
        "independently_promoted": list(result.selected_candidate_ids),
        "attempt_budget": exp.attempt_budget,
        "attempts_started": result.attempts_started,
        "measured_candidates": len(measured_entries),
        "attempts": attempts,
        **(
            {
                "ablation": research,
                "physical_admission_counts": {
                    status: sum(
                        binding["physical_admission_status"] == status for binding in refs.values()
                    )
                    for status in ("NOT_ADMITTED", "MEASURED", "UNAVAILABLE")
                },
                "resource_totals": {
                    name: inference_totals(calls) for name, calls in profiling.items()
                },
                "inference_routes": {
                    name: [
                        dict(
                            route=dict(zip(("model_returned", "provider_actual"), pair)),
                            count=count,
                        )
                        for pair, count in Counter(
                            (e.get("model_returned"), e.get("provider_actual")) for e in calls
                        ).items()
                    ]
                    for name, calls in profiling.items()
                },
            }
            if profiling is not None
            else {}
        ),
        "uncompleted_attempt_events": [
            {k: e.get(k) for k in ("event", "attempt_id", "reason", "error_code", "stage")}
            for e in events
            if e["event"] in {"INTERRUPTED", "INFERENCE_FAILED"}
        ],
        "task_counts": {
            tid: dict(Counter(a["tasks"][tid]["status"] for a in attempts)) for tid, _, _ in TASKS
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--campaign-root", type=Path, action="append", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--expected-campaigns", type=int)
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    p.add_argument("--measurement-policy", type=Path)
    p.add_argument("--measurement-dir", type=Path)
    args = p.parse_args()
    repo = args.repo.resolve(strict=True)
    supplement = None
    if bool(args.measurement_policy) != bool(args.measurement_dir):
        p.error("--measurement-policy and --measurement-dir must be supplied together")
    if args.measurement_policy:
        from scripts.benchmark.measurements import MeasurementPass

        target = args.measurement_dir.resolve()
        for root in args.campaign_root:
            root = root.resolve(strict=True)
            if target.is_relative_to(root) or root.is_relative_to(target):
                p.error("Supplemental directory must be disjoint from all campaign roots")
        supplement = MeasurementPass(args.measurement_policy, target, repo)
    reports, rejected = [], []
    seen = set()
    for root in args.campaign_root:
        paths = sorted(root.glob("*/*/result.json"))
        if not paths:
            rejected.append({"result": str(root), "reason": "No campaign results found"})
        for path in paths:
            try:
                report = audit(path, repo, supplement=supplement)
                if report["campaign_id"] in seen:
                    raise ValueError("Duplicate campaign ID")
                seen.add(report["campaign_id"])
                reports.append(report)
            except (KeyError, ValueError, OSError, RuntimeError) as exc:
                rejected.append({"result": str(path), "reason": str(exc)})
    if args.expected_campaigns is not None and len(reports) != args.expected_campaigns:
        rejected.append({"reason": f"Expected {args.expected_campaigns} valid campaigns"})
    output = {
        "schema_version": "rtlrecipe.benchmark.cohort.v1",
        "tasks": [{"id": i, "family": f, "task": n} for i, f, n in TASKS],
        **({"supplemental_measurement_policy_sha256": supplement.policy_sha} if supplement else {}),
        "campaigns": reports,
        "rejected": rejected,
        "design_campaign_counts": dict(Counter(r["status"] for r in reports)),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(output, handle, indent=2, allow_nan=False)
        handle.write("\n")
    print(
        json.dumps(
            {"campaigns": len(reports), "rejected": len(rejected), "output": str(args.output)}
        )
    )
    return 1 if rejected or not reports else 0


if __name__ == "__main__":
    raise SystemExit(main())
