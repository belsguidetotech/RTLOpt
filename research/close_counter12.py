"""Close a Counter12 reference experiment from existing verified artifacts.

This is an evidence *auditor*, not a new EDA run, an optimizer, or a source freeze.
The original source snapshot and both physical-campaign evaluations must exist.
No generated result is interpreted as an ablation or proof of PPA improvement.

Usage: python -m research.close_counter12 --help
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any


class CloseoutError(ValueError):
    """The closeout artifacts do not establish the claimed evidence chain."""


def _load(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise CloseoutError(f"Missing/unsafe evidence: {path}")
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CloseoutError(f"Invalid JSON: {path}") from exc
    if not isinstance(result, dict):
        raise CloseoutError(f"JSON object required: {path}")
    return result


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_source_snapshot(repo: Path, snapshot: dict[str, Any]) -> None:
    commit = snapshot.get("orchestrator_source_commit")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise CloseoutError("Snapshot has no pinned 40-character Git source commit")
    sources = snapshot.get("tracked_source_sha256")
    if not isinstance(sources, dict) or not sources:
        raise CloseoutError("Snapshot has no source hash manifest")
    for relative, sha in sources.items():
        if not isinstance(relative, str) or not isinstance(sha, str):
            raise CloseoutError("Malformed tracked source entry")
        if Path(relative).is_absolute() or ".." in Path(relative).parts:
            raise CloseoutError(f"Unsafe tracked source path: {relative}")
        result = subprocess.run(
            ["git", "-C", str(repo), "show", f"{commit}:{relative}"],
            capture_output=True,
            check=False,
        )
        if result.returncode or hashlib.sha256(result.stdout).hexdigest() != sha:
            raise CloseoutError(f"Frozen source revision missing or mismatched: {relative}")


def _verify_snapshot_inputs(snapshot: dict[str, Any]) -> tuple[Path, Path]:
    evidence = snapshot.get("evidence")
    if not isinstance(evidence, dict):
        raise CloseoutError("Missing frozen evidence manifest")
    paths: dict[str, Path] = {}
    for key in ("design_manifest", "baseline_report", "evaluation", "comparison"):
        entry = evidence.get(key)
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise CloseoutError(f"Snapshot missing {key} path")
        path = Path(entry["path"])
        if path.is_symlink() or not path.is_file() or _digest(path) != entry.get("sha256"):
            raise CloseoutError(f"Snapshot input changed or missing: {key}: {path}")
        paths[key] = path
    return paths["evaluation"], paths["comparison"]


def _physical_events(experiments: Path, campaign_id: str) -> dict[str, str]:
    path = experiments / f"{campaign_id}-physical.jsonl"
    if path.is_symlink() or not path.is_file():
        raise CloseoutError(f"Missing physical ledger: {path}")
    by_candidate: dict[str, str] = {}
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CloseoutError(f"Malformed physical ledger line {idx}") from exc
        if event.get("event") != "PHYSICAL_EVALUATION_ATTACHED":
            continue
        if event.get("campaign_id") != f"{campaign_id}-physical":
            raise CloseoutError("Physical event from wrong campaign")
        candidate, evaluation = event.get("candidate_id"), event.get("evaluation_id")
        if not isinstance(candidate, str) or not isinstance(evaluation, str):
            raise CloseoutError("Missing physical identity")
        if candidate in by_candidate:
            raise CloseoutError(f"Duplicate attached physical evaluation: {candidate}")
        by_candidate[candidate] = evaluation
    return by_candidate


def _verified_row(
    evaluation: Path, comparison: Path, *, candidate_id: str, run_id: str, kind: str
) -> dict[str, Any]:
    if not evaluation.is_file() or evaluation.is_symlink():
        raise CloseoutError(f"Missing evaluated candidate: {evaluation}")
    if not comparison.is_file() or comparison.is_symlink():
        raise CloseoutError(f"Missing original paired physical comparison: {comparison}")
    from research.collect import collect

    row = collect(
        evaluation=evaluation,
        comparison=comparison,
        trial_id=f"counter12-{kind}-{run_id}",
        split="pilot",
        method=kind,
    )
    if (
        row.get("candidate_id") != candidate_id
        or row.get("physical_run_id") != run_id
        or row.get("design_id") != "counter_12"
        or row.get("formal_status") != "PROVED"
        or row.get("physical_status") != "PASS"
        or row.get("overall_status") != "ELIGIBLE"
        or row.get("physical_selection") not in {"NO_GAIN", "IMPROVEMENT", "TRADEOFF"}
    ):
        raise CloseoutError(f"Failed verified candidate/run binding: {candidate_id}, {run_id}")
    return row


def _tabular(row: dict[str, Any], kind: str) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "kind": kind,
        "design_id": row["design_id"],
        "candidate_id": row["candidate_id"],
        "physical_run_id": row["physical_run_id"],
        "formal_status": row["formal_status"],
        "physical_status": row["physical_status"],
        "selection": row["physical_selection"],
        "power_basis": row["power_basis"],
        "energy_status": row["energy_status"],
    }
    for metric in (
        "final_stdcell_area_um2",
        "setup_wns_ns",
        "hold_wns_ns",
        "estimated_fmax_mhz",
        "estimated_power_mw",
    ):
        entry = row.get("ppa_metrics", {}).get(metric, {})
        for part in ("baseline", "candidate", "candidate_minus_baseline"):
            fields[f"{metric}_{part}"] = entry.get(part)
    return fields


def close_counter12(
    *,
    repo: Path,
    snapshot_path: Path,
    audit_path: Path,
    experiments: Path,
    physical_reports: Path,
    campaign_id: str,
    initial_learning: Path,
) -> dict[str, Any]:
    repo = repo.resolve(strict=True)
    snapshot = _load(snapshot_path)
    audit = _load(audit_path)
    if snapshot.get("status") != "AUDITED_SNAPSHOT" or snapshot.get("design_id") != "counter_12":
        raise CloseoutError("Snapshot is not an audited Counter12 source/evidence checkpoint")
    if audit.get("status") != "VERIFIED_FEEDBACK_CHAIN" or audit.get("campaign_id") != campaign_id:
        raise CloseoutError("Feedback report is missing or belongs to a different campaign")
    if audit.get("design_id") != "counter_12" or audit.get("iteration_count", 0) < 2:
        raise CloseoutError("Feedback report is not a complete Counter12 two-iteration audit")
    _verify_source_snapshot(repo, snapshot)
    frozen_evaluation, frozen_comparison = _verify_snapshot_inputs(snapshot)
    manifest = Path(snapshot["evidence"]["design_manifest"]["path"])
    baseline = Path(snapshot["evidence"]["baseline_report"]["path"])
    # Recompute the chain from immutable proposals and physical ledger; do not trust audit JSON alone.
    from research.audit_feedback_chain import audit_feedback_chain

    recalculated = audit_feedback_chain(
        output_dir=experiments,
        campaign_id=campaign_id,
        manifest=manifest,
        baseline_report=baseline,
        initial_learning=initial_learning,
        min_iterations=2,
    )
    if audit != recalculated:
        raise CloseoutError("Saved feedback audit differs from freshly recomputed ledger audit")
    frozen_row = _verified_row(
        frozen_evaluation,
        frozen_comparison,
        candidate_id=snapshot["candidate_id"],
        run_id=str(snapshot["physical_run_id"]),
        kind="frozen_pilot",
    )
    if frozen_row["physical_selection"] != snapshot.get("physical_selection"):
        raise CloseoutError("Frozen selection differs from revalidated evaluation")
    rows: list[dict[str, Any]] = [frozen_row]
    physical_events = _physical_events(experiments, campaign_id)
    for attempt in audit["attempts"]:
        candidate = attempt["candidate_id"]
        physical_id = physical_events.get(candidate)
        if not physical_id:
            raise CloseoutError(f"No physical evaluation for audited candidate: {candidate}")
        if not re.fullmatch(r"ppa-[0-9]+-[a-f0-9]+-auto-[0-9]+", physical_id):
            raise CloseoutError(f"Unexpected physical evaluation identity: {physical_id}")
        run_id = physical_id.split("-")[1]
        evaluation = experiments / candidate / "evaluations" / physical_id / "evaluation.json"
        comparison = physical_reports / run_id / "physical-evidence" / "comparison.json"
        row = _verified_row(
            evaluation,
            comparison,
            candidate_id=candidate,
            run_id=run_id,
            kind="feedback_chain_demo",
        )
        if row["candidate_sha256"] != attempt["candidate_sha256"]:
            raise CloseoutError(f"Audited proposal differs from physical candidate: {candidate}")
        if row["evaluation_id"] != physical_id:
            raise CloseoutError(f"Physical evaluation identity mismatch: {physical_id}")
        rows.append(row)
    ids = [row["physical_run_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise CloseoutError("Duplicate physical run, cannot count replays as new measurements")
    return {
        "schema_version": "1.0",
        "status": "COUNTER12_REFERENCE_CLOSED",
        "claim_scope": "Infrastructure feasibility and feedback lineage only; NOT causal PPA improvement",
        "snapshot_sha256": _digest(snapshot_path),
        "feedback_audit_sha256": _digest(audit_path),
        "frozen_source_commit": snapshot["orchestrator_source_commit"],
        "physical_execution_commit": snapshot.get("physical_execution_commit"),
        "frozen_snapshot_run_id": str(snapshot["physical_run_id"]),
        "feedback_campaign_id": campaign_id,
        "feedback_iterations": audit["iteration_count"],
        "physical_runs": ids,
        "observations": [
            _tabular(row, "frozen_pilot" if i == 0 else "feedback_chain_demo")
            for i, row in enumerate(rows)
        ],
        "record_sha256": [row["evaluation_sha256"] for row in rows],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--experiments", type=Path, required=True)
    parser.add_argument("--physical-reports", type=Path, required=True)
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--initial-learning", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    record = close_counter12(
        repo=args.repo,
        snapshot_path=args.snapshot,
        audit_path=args.audit,
        experiments=args.experiments,
        physical_reports=args.physical_reports,
        campaign_id=args.campaign_id,
        initial_learning=args.initial_learning,
    )
    if args.output_dir.exists():
        raise CloseoutError(f"Refusing to overwrite prior closeout: {args.output_dir}")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    json_path = args.output_dir / "closeout.json"
    csv_path = args.output_dir / "counter12_physical_evidence.csv"
    with json_path.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")
    with csv_path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(record["observations"][0]))
        writer.writeheader()
        writer.writerows(record["observations"])
    print(
        json.dumps(
            {"status": record["status"], "runs": record["physical_runs"], "output": str(json_path)}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
