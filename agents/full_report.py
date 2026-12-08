"""Read-only, hash-checked reports for native closed-loop Academy trials."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def checked(ref, root):
    path = Path(ref["path"])
    if (
        path.is_symlink()
        or not path.resolve().is_relative_to(root.resolve())
        or digest(path) != ref["sha256"]
    ):
        raise ValueError(f"Invalid evidence reference: {path}")
    return path


def events(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def atomic_text(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def json_out(path, payload):
    atomic_text(path, json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n")


def csv_out(path, rows, fields):
    import io

    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    atomic_text(path, buf.getvalue())


def metric_rows(evaluation, candidate_id, iteration):
    out = []
    metrics = (evaluation.get("ppa_comparison") or {}).get("metrics", {})
    for name, m in sorted(metrics.items()):
        if m.get("status") != "COMPARABLE" or m["candidate"].get("endpoint") != "post_route":
            continue
        out.append(
            dict(
                candidate_id=candidate_id,
                iteration=iteration,
                metric=name,
                baseline=m["baseline"]["value"],
                candidate=m["candidate"]["value"],
                unit=m["candidate"].get("unit"),
                absolute_change=m.get("absolute_change"),
                relative_change_pct=m.get("relative_change_pct"),
                settings_sha256=m["candidate"].get("settings_sha256"),
            )
        )
    return out


def _get_reflection(root, cid, campaign, evaluation_path, deterministic, reflective):
    if not reflective:
        return "DETERMINISTIC", hashlib.sha256(deterministic.encode()).hexdigest()
    p = root / cid / "reflections" / f"{campaign}-unified.json"
    seal = root / cid / "reflections" / f"{campaign}-unified.seal.json"
    if not p.is_file():
        return "MISSING", None
    r = read(p)
    if r.get("status") != "REFLECTION_ACCEPTED":
        return r.get("status", "FAILED"), None
    if not seal.is_file():
        return "UNSEALED", None
    if read(seal).get("receipt_sha256") != digest(p):
        raise ValueError(f"Reflection seal mismatch: {p}")
    if r.get("evaluation_sha256") != digest(evaluation_path):
        raise ValueError(f"Reflection evaluated different bytes: {p}")
    if r.get("deterministic_feedback_sha256") != hashlib.sha256(deterministic.encode()).hexdigest():
        raise ValueError(f"Reflection feedback input changed: {p}")
    if r.get("feedback_sha256") != read(seal).get("feedback_sha256"):
        raise ValueError(f"Reflection feedback seal mismatch: {p}")
    return "REFLECTION_ACCEPTED", r["feedback_sha256"]


def build_report(
    trial: Path, out: Path, *, campaign: str, budget: int, reflective: bool, returncode: int
):
    from agents.physical_selection import classify_physical_evaluation, pareto_front
    from agents.schemas import EvaluationResult

    trial = trial.resolve()
    ledger = trial / f"{campaign}.jsonl"
    pl = trial / f"{campaign}-physical.jsonl"
    result = read(trial / "result.json") if (trial / "result.json").is_file() else None
    if result:
        if checked(result["ledger"], trial) != ledger:
            raise ValueError("Unexpected primary ledger")
        checked(result["experiment"], trial)
        if pl.exists():
            refs = [r for r in result["evidence"] if Path(r["path"]) == pl]
            if len(refs) != 1:
                raise ValueError("Physical ledger absent from final evidence")
            checked(refs[0], trial)
    primary = events(ledger)
    starts = {e["iteration"]: e for e in primary if e["event"] == "STARTED"}
    terminals = {
        e["iteration"]: e
        for e in primary
        if e["event"] in {"COMPLETED", "INFERENCE_FAILED", "INTERRUPTED"}
    }
    if len(starts) != sum(e["event"] == "STARTED" for e in primary):
        raise ValueError("Duplicate iteration reservations")
    attached = {}
    for e in events(pl):
        if e["event"] != "PHYSICAL_EVALUATION_ATTACHED":
            continue
        ep = checked(e["evaluation"], trial)
        lp = checked(e["learning"], trial)
        checked(e["proposal"], trial)
        evaluation = EvaluationResult.model_validate_json(ep.read_bytes())
        selection = classify_physical_evaluation(evaluation).as_dict()
        if selection != e["selection"] or evaluation.candidate_id != e["candidate_id"]:
            raise ValueError("Attached physical selection mismatch")
        if e["candidate_id"] in attached:
            raise ValueError("More than one physical attachment for candidate")
        attached[e["candidate_id"]] = (ep, read(lp), evaluation.model_dump(mode="json"), selection)
    rows, physical_metrics, entries = [], [], []
    inference_events = []
    seen_inference_files = set()
    all_feedback_transitions = physical_feedback_transitions = 0
    for iteration, start in sorted(starts.items()):
        e = terminals.get(iteration, {})
        cid = e.get("candidate_id")
        row = dict(
            iteration=iteration,
            candidate_id=cid,
            disposition=e.get("disposition", e.get("event", "PENDING")),
            local_status=None,
            formal=None,
            generic_reduction_pct=None,
            physical_status="NOT_RUN",
            reflection_status="NOT_REQUIRED",
            feedback_to_next=False,
            physical_feedback_to_next=False,
            selected=bool(result and cid in result["selected_candidate_ids"]),
            physical_run_id=None,
        )
        if e.get("event") == "COMPLETED":
            refs = e.get("artifacts", {})
            for ref in refs.values():
                checked(ref, trial)
            if "inference_calls" in refs:
                inference_path = checked(refs["inference_calls"], trial)
                if inference_path not in seen_inference_files:
                    seen_inference_files.add(inference_path)
                    for inf in read(inference_path).get("events", []):
                        if isinstance(inf, dict):
                            inference_events.append(
                                {"role": "designer", "candidate_id": cid, "event": inf}
                            )
            if "evaluation" in refs:
                ep = checked(refs["evaluation"], trial)
                local = read(ep)
                row["local_status"] = local["overall_status"]
                row["formal"] = local["formal_equivalence"]["status"]
                metric = local.get("generic_cell_count") or {}
                delta = metric.get("relative_change_pct")
                row["generic_reduction_pct"] = -delta if delta is not None else None
                eligible = (
                    row["formal"] == "PROVED"
                    and row["local_status"] in {"VERIFIED", "ELIGIBLE"}
                    and all(
                        local["stages"].get(k, {}).get("status") == "PASS"
                        for k in ("compilation", "functional_simulation", "generic_synthesis")
                    )
                )
                deterministic = read(checked(refs["learning"], trial))["feedback_for_designer"]
                if cid in attached and eligible and e.get("disposition") == "EVALUATED":
                    ep, physical_learning, physical, selection = attached[cid]
                    deterministic = physical_learning["feedback_for_designer"]
                    row["physical_status"] = selection["status"]
                    entries.append({"candidate_id": cid, "selection": selection})
                    physical_metrics.extend(metric_rows(physical, cid, iteration))
                    session = (
                        trial
                        / cid
                        / "physical_automation"
                        / f"{campaign}-physical"
                        / "session.json"
                    )
                    if session.exists():
                        state = read(session)
                        if state.get("stage") != "ATTACHED" or state.get(
                            "evaluation_sha256"
                        ) != digest(ep):
                            raise ValueError("Physical session disagrees with attached evaluation")
                        row["physical_run_id"] = state.get("run_id")
                elif eligible:
                    row["physical_status"] = "MISSING_OR_FAILED"
                    deterministic = (
                        "PHYSICAL_RUN_FAILED: No valid routed PPA evidence; do not claim a gain. "
                        + deterministic
                    )[:2048]
                if e.get("disposition") == "EVALUATED":
                    status, feedback_sha = _get_reflection(
                        trial, cid, campaign, ep, deterministic, reflective
                    )
                    row["reflection_status"] = status
                    nxt = starts.get(iteration + 1)
                    row["feedback_to_next"] = bool(
                        nxt and feedback_sha and nxt.get("learner_feedback_sha256") == feedback_sha
                    )
                    row["physical_feedback_to_next"] = bool(
                        row["feedback_to_next"] and cid in attached and eligible
                    )
                    all_feedback_transitions += row["feedback_to_next"]
                    physical_feedback_transitions += row["physical_feedback_to_next"]
        rows.append(row)
    for journal in sorted(trial.glob("*/reflections/unified-inference/*.result.json")):
        record = read(journal)
        intent = journal.with_name(journal.name.replace(".result.json", ".intent.json"))
        if not intent.is_file() or record.get("intent_sha256") != digest(intent):
            raise ValueError(f"Inference journal integrity mismatch: {journal}")
        inference_events.append(
            {
                "role": "learner",
                "candidate_id": journal.parents[2].name,
                "event": record.get("inference") or {},
                "status": record.get("status"),
                "failure_code": record.get("failure_code"),
            }
        )
    resource = {}
    for role in ("designer", "learner"):
        ev = [x["event"] for x in inference_events if x["role"] == role]
        costs = [e.get("cost_usd") for e in ev]
        resource[role] = {
            "recorded_calls": len(ev),
            "reported_cost_usd": sum(x for x in costs if type(x) in (int, float)),
            "unknown_cost_calls": sum(type(x) not in (int, float) for x in costs),
            "reported_completion_tokens": sum(
                (e.get("usage") or {}).get("completion_tokens") or 0 for e in ev
            ),
            "reported_reasoning_tokens": sum(
                (e.get("usage") or {}).get("reasoning_tokens") or 0 for e in ev
            ),
        }
    front = [x["candidate_id"] for x in pareto_front(entries)]
    if result and set(front) != set(result["selected_candidate_ids"]):
        raise ValueError("Reported Pareto front differs from final decision")
    dispositions = dict(Counter(r["disposition"] for r in rows))
    unresolved = [
        r
        for r in rows
        if r["physical_status"] == "MISSING_OR_FAILED"
        or r["reflection_status"] not in {"DETERMINISTIC", "REFLECTION_ACCEPTED", "NOT_REQUIRED"}
        or r["disposition"] in {"PENDING", "INFERENCE_FAILED", "INTERRUPTED"}
    ]
    complete = bool(
        result
        and returncode == 0
        and result["attempts_started"] == budget
        and result["stop_reason"] == "BUDGET_EXHAUSTED"
        and not unresolved
    )
    status = (
        ("COMPLETE" if entries else "COMPLETE_NO_PHYSICAL_ELIGIBLE") if complete else "INCOMPLETE"
    )
    summary = dict(
        campaign=campaign,
        status=status,
        process_exit_code=returncode,
        budget=budget,
        reserved=len(starts),
        dispositions=dispositions,
        physical_evaluations=len(entries),
        physical_assessments=dict(Counter(e["selection"]["status"] for e in entries)),
        accepted_reflections=sum(r["reflection_status"] == "REFLECTION_ACCEPTED" for r in rows),
        feedback_transitions=all_feedback_transitions,
        physical_feedback_transitions=physical_feedback_transitions,
        closed_loop_physical_feedback_demonstrated=physical_feedback_transitions > 0,
        selected_candidate_ids=front,
        unresolved_attempts=[r["iteration"] for r in unresolved],
        final_result_available=result is not None,
        learner="reflective" if reflective else "deterministic",
    )
    summary["inference_usage"] = resource
    json_out(out / "summary.json", summary)
    json_out(
        out / "inference_usage.json",
        {
            "summary": resource,
            "events": inference_events,
            "scope": "Only persisted inference receipts; missing or ambiguous calls are not estimated. Excludes EDA charges.",
        },
    )
    json_out(out / "attempts.json", rows)
    json_out(out / "pareto.json", entries)
    fields = [
        "iteration",
        "candidate_id",
        "disposition",
        "local_status",
        "formal",
        "generic_reduction_pct",
        "physical_status",
        "reflection_status",
        "feedback_to_next",
        "physical_feedback_to_next",
        "selected",
        "physical_run_id",
    ]
    csv_out(out / "attempts.csv", rows, fields)
    csv_out(
        out / "physical_metrics.csv",
        physical_metrics,
        [
            "candidate_id",
            "iteration",
            "metric",
            "baseline",
            "candidate",
            "unit",
            "absolute_change",
            "relative_change_pct",
            "settings_sha256",
        ],
    )
    lines = [
        f"# Academy full workflow: {campaign}",
        "",
        f"**Status: {status}**",
        "",
        f"- Reserved attempts: {len(starts)}/{budget}",
        f"- Physical evaluations: {len(entries)}",
        f"- Accepted reflective lessons: {summary['accepted_reflections']}",
        f"- Hash-matched physical feedback transitions into a subsequent Designer call: {physical_feedback_transitions}",
        f"- Strict Pareto front: {', '.join(front) or 'none'}",
        f"- Unresolved attempts: {summary['unresolved_attempts']}",
        "",
        "| Attempt | Candidate | Local verdict | Formal | Physical | Reflection | Physical feedback reused |",
        "|---:|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            "| "
            + " | ".join(
                str(r[k] if r[k] is not None else "—")
                for k in [
                    "iteration",
                    "candidate_id",
                    "local_status",
                    "formal",
                    "physical_status",
                    "reflection_status",
                    "physical_feedback_to_next",
                ]
            )
            + " |"
        )
    lines += [
        "",
        "## Measured physical metrics",
        "",
        "| Candidate | Metric | Baseline | Candidate | Unit |",
        "|---|---|---:|---:|---|",
    ]
    for m in physical_metrics:
        lines.append(
            "| "
            + " | ".join(
                str(m[k]) for k in ["candidate_id", "metric", "baseline", "candidate", "unit"]
            )
            + " |"
        )
    lines += [
        "",
        "## Recorded inference usage",
        "",
        "| Role | Calls with receipts | Reported cost (USD) | Unknown cost calls | Completion tokens | Reasoning tokens |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for role, r in resource.items():
        lines.append(
            f"| {role} | {r['recorded_calls']} | {r['reported_cost_usd']:.6f} | {r['unknown_cost_calls']} | {r['reported_completion_tokens']} | {r['reported_reasoning_tokens']} |"
        )
    lines += [
        "",
        "Only persisted events are counted. Provider-reported usage can be inconsistent; missing costs are not imputed.",
        "",
        "## Evidence boundary",
        "",
        "- Formal equivalence and comparable routed measurements, not LLM claims, authorize selection.",
        "- Power is estimated under the recorded activity assumptions, not silicon energy.",
        "- Incomplete campaigns are not treated as no-improvement results.",
        "- A successful reflection is a strategy hypothesis, not a proof of its explanation.",
        "- A physical-feedback transition is counted only when the next reserved Designer attempt records the exact feedback hash.",
        "- Reports are derived from immutable native ledgers; no model or EDA calls are made by the reporter.",
    ]
    atomic_text(out / "report.md", "\n".join(lines) + "\n")
    return summary
