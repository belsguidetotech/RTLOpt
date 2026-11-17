"""Reconcile per-design Experiment D jobs and export auditable Table V/figures.

No inference or physical work is dispatched. Download each job bundle back to
its recorded workspace path: immutable receipts contain absolute artifact paths.
An unavailable source artifact blocks reconciliation, never weakens validation.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from research.dac_report import VectorFigure, read_object, sha256, table
from research.generalization_table import COMPACT_FIELDS, FIELDS, build_table_v, validate_schedule

DESIGNS = {"counter_12", "rtlopt_mac", "rtlopt_alu64", "rtlopt_fsm"}
METRICS = {
    "final_stdcell_area_um2": "Routed standard-cell area",
    "estimated_fmax_mhz": "Estimated routed Fmax",
    "estimated_power_mw": "Estimated routed power (default activity; not energy)",
}


def _inventory(root: Path) -> list[dict]:
    inventory = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Symlink in evidence bundle refused: {path}")
        if path.is_file():
            if path.name == "execution.lock":
                raise ValueError("An executing or unreconciled stale trial lock is present")
            inventory.append({"path": str(path.resolve()), "sha256": sha256(path)})
    return inventory


def load_bundles(schedule: dict, bundles: dict[str, Path]) -> tuple[list, dict, dict, list]:
    """Select assigned design only and require common source/preregistration hashes."""
    validate_schedule(schedule)
    expected = {task["design_id"] for task in schedule["tasks"]}
    if set(bundles) != expected:
        raise ValueError("Exactly one bundle per frozen design is required")
    records, states, roots, sources = [], [], {}, []
    common = None
    observed_runs: set[str] = set()
    task_by_id = {task["trial_id"]: task for task in schedule["tasks"]}
    for design, root in sorted(bundles.items()):
        sources.extend(_inventory(root))
        frozen = root / "manifests/pilot_schedule.json"
        preregistration = read_object(root / "manifests/preregistration.json")
        local_schedule = read_object(frozen)
        validate_schedule(local_schedule)

        def comparable(value):
            return {key: item for key, item in value.items() if key != "created_at_utc"}

        if (
            comparable(local_schedule) != comparable(schedule)
            or sha256(frozen) != preregistration["schedule_sha256"]
        ):
            raise ValueError("Job schedule differs from common frozen preregistration")
        if sha256(root / "manifests/plan.toml") != preregistration["plan_sha256"]:
            raise ValueError("Job plan differs from preregistration")
        from research.benchmark_harness import _canonical, _hash

        source = preregistration["source"]
        if _hash(_canonical(source["files_sha256"])) != source["tree_sha256"]:
            raise ValueError("Invalid source tree hash in job preregistration")
        identity = (preregistration["plan_sha256"], source["commit"], source["tree_sha256"])
        if common is not None and identity != common:
            raise ValueError("Per-design jobs used different frozen plan or implementation")
        common = identity
        readiness = read_object(root / "manifests/readiness.json")
        assigned = [state for state in readiness["designs"] if state["design_id"] == design]
        if len(assigned) != 1:
            raise ValueError("Missing or duplicate assigned-design readiness audit")
        states.extend(assigned)
        for path in sorted((root / "trials").glob("*.json")):
            record = read_object(path)
            task = task_by_id.get(record.get("trial_id"))
            if task is None or record.get("design_id") != task["design_id"]:
                raise ValueError("Job bundle contains an unknown or substituted trial")
            if record["design_id"] != design:
                if record.get("status") != "BLOCKED_NOT_EXECUTED" or record.get("attempts"):
                    raise ValueError("Per-design job executed another design")
                continue
            records.append(record)
            roots[record["trial_id"]] = root
        for ledger in (root / "raw/executor").glob("*/events.jsonl"):
            task = task_by_id.get(ledger.parent.name)
            if task is None or task["design_id"] != design:
                raise ValueError("Per-design bundle contains another design's execution ledger")
            from research.trial_executor import TrialStore

            store = TrialStore(root, task, schedule["input_fingerprint_sha256"])
            store.verify()
            for event in store.events:
                payload = event["payload"]
                if event["event"] != "DONE" or not payload["key"].endswith(":physical"):
                    continue
                run = str(payload["result"].get("run_id", ""))
                if not run.isdecimal() or int(run) <= 0 or run in observed_runs:
                    raise ValueError("Duplicate or invalid physical run across per-design jobs")
                observed_runs.add(run)
    return records, {"designs": states}, roots, sources


def observations(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Only audited terminal prospective trials supply measured distributions."""
    candidates, trials = [], []
    for record in records:
        if not (
            record.get("status") == "COMPLETED"
            and record.get("evidence_origin") == "NEW_PREREGISTERED_TRIAL"
            and record.get("confirmatory_eligible") is True
            and record.get("budget_audited") is True
            and record.get("feedback_lineage_audited") is True
        ):
            continue
        identity = {key: record[key] for key in ("trial_id", "design_id", "arm", "model")}
        trials.append(
            {
                **identity,
                **{
                    key: record.get(key)
                    for key in (
                        "model_calls",
                        "total_tokens",
                        "measured_cost_usd",
                        "observed_execution_wall_seconds",
                        "physical_scoring_runs",
                    )
                },
                "role_usage": record.get("role_usage"),
                "ledger_sha256": record["ledger_sha256"],
            }
        )
        for attempt in record["attempts"]:
            if attempt.get("physical_run_id") is None:
                continue
            evidence = attempt["collected_evidence"]
            for metric, values in evidence["ppa_metrics"].items():
                if metric not in METRICS:
                    continue
                for key in ("baseline", "candidate", "relative_change_pct"):
                    value = values.get(key)
                    if value is not None and (
                        type(value) not in (int, float) or not math.isfinite(value)
                    ):
                        raise ValueError("Non-finite physical observation")
                candidates.append(
                    {
                        **identity,
                        "attempt": attempt["attempt"],
                        "physical_run_id": str(attempt["physical_run_id"]),
                        "physical_selection": attempt["physical_selection"],
                        "metric": metric,
                        **values,
                        "ledger_sha256": record["ledger_sha256"],
                    }
                )
    return candidates, trials


def _number(value: Any) -> str:
    return "unavailable" if value is None else f"{value:.5g}"


def figures(
    output: Path, rows: list[dict], candidates: list[dict], trials: list[dict], binding: str
):
    """Vector plots use only exported observations; empty panels state unavailable."""
    subtitle = f"Source manifest SHA-256: {binding[:24]}... (full hash in figure_sources.json)"
    success = VectorFigure("Experiment D: success at bounded K", subtitle)
    for i, row in enumerate(rows):
        y = 91 + 24 * i
        success.text(22, y, f"{row['design_id']} / {row['arm']}", 9)
        rate = row["success_at_k"]
        if rate is not None:
            success.rect(290, y - 9, 210 * rate, 10)
        success.text(
            510,
            y,
            f"{_number(rate)}; n={row['audited_completed_trials']}/{row['planned_trials']}",
            9,
        )
    success.text(
        22,
        405,
        "Denominator: audited completed independent trials; blocked/unfinished excluded.",
        10,
    )
    success.save(output, "figure_d_success_at_k")
    for metric, title in METRICS.items():
        plot = VectorFigure(title, subtitle)
        values = [
            r for r in candidates if r["metric"] == metric and r["relative_change_pct"] is not None
        ]
        bound = max([abs(r["relative_change_pct"]) for r in values] or [1]) or 1
        plot.line(490, 75, 490, 374)
        for i, row in enumerate(rows):
            y = 91 + 24 * i
            plot.text(22, y, f"{row['design_id']} / {row['arm']}", 9)
            selected = [
                r for r in values if r["design_id"] == row["design_id"] and r["arm"] == row["arm"]
            ]
            for r in selected:
                x = 490 + 145 * r["relative_change_pct"] / bound
                plot.rect(x - 2, y - 7, 4, 7)
            if not selected:
                plot.text(340, y, "unavailable", 9)
        plot.text(320, 389, f"{-bound:.4g}%                 0                 +{bound:.4g}%", 10)
        plot.text(
            22, 408, "Candidate-minus-matched-baseline (%); points are candidate observations.", 10
        )
        plot.save(output, f"figure_d_distribution_{metric}")
    for field, title in (
        ("total_tokens", "Observed model tokens per completed trial"),
        ("measured_cost_usd", "Provider-reported inference cost per completed trial (USD)"),
        ("observed_execution_wall_seconds", "Observed execution wall time per completed trial (s)"),
    ):
        plot = VectorFigure(title, subtitle)
        measured = [r for r in trials if type(r.get(field)) in (int, float)]
        maximum = max([r[field] for r in measured] or [1]) or 1
        for i, row in enumerate(rows):
            y = 91 + 24 * i
            plot.text(22, y, f"{row['design_id']} / {row['arm']}", 9)
            selected = [
                r[field]
                for r in measured
                if r["design_id"] == row["design_id"] and r["arm"] == row["arm"]
            ]
            for value in selected:
                plot.rect(320 + 300 * value / maximum, y - 7, 4, 7)
            if not selected:
                plot.text(340, y, "unavailable", 9)
        plot.text(
            22,
            405,
            f"Scale: 0 to {maximum:.5g}; missing provider usage cost remains unavailable.",
            10,
        )
        plot.save(output, f"figure_d_distribution_{field}")
    for design in sorted({r["design_id"] for r in rows}):
        plot = VectorFigure(f"{design}: verified physical trajectories", subtitle)
        observed = [r for r in candidates if r["design_id"] == design]
        if not observed:
            plot.text(60, 180, "No independently verified routed trajectory observations", 15)
            plot.text(60, 215, "Planned attempts are not experimental measurements.", 12)
        else:
            for metric_index, metric in enumerate(METRICS):
                metric_rows = [
                    r
                    for r in observed
                    if r["metric"] == metric and r["relative_change_pct"] is not None
                ]
                bound = max([abs(r["relative_change_pct"]) for r in metric_rows] or [1]) or 1
                centre = 120 + metric_index * 110
                plot.text(22, centre - 35, metric, 10)
                plot.line(290, centre, 640, centre)
                for trial_index, trial in enumerate(sorted({r["trial_id"] for r in metric_rows})):
                    trajectory = sorted(
                        [r for r in metric_rows if r["trial_id"] == trial],
                        key=lambda r: r["attempt"],
                    )
                    previous = None
                    for row in trajectory:
                        point = (
                            300 + 280 * (row["attempt"] - 1),
                            centre - 28 * row["relative_change_pct"] / bound,
                        )
                        plot.rect(
                            point[0] - 2,
                            point[1] - 2,
                            4,
                            4,
                            ("#376d9b", "#a26435", "#699345")[trial_index % 3],
                        )
                        if previous:
                            plot.line(*previous, *point)
                        previous = point
                plot.text(300, centre + 43, f"attempt 1             attempt 2; +/- {bound:.4g}%", 9)
            plot.text(22, 408, "Lines join actual receipts within one independent trial only.", 10)
        plot.save(output, f"figure_d_trajectories_{design}")


def reconcile(*, schedule_path: Path, bundles: dict[str, Path], output_dir: Path) -> list[dict]:
    schedule = read_object(schedule_path)
    records, readiness, roots, sources = load_bundles(schedule, bundles)
    rows = build_table_v(
        schedule=schedule, readiness=readiness, records=records, results_dirs=roots
    )
    candidate_rows, trial_rows = observations(records)
    output_dir.mkdir(parents=True, exist_ok=False)
    table(output_dir, "table5_cross_design_generalization", rows, FIELDS)
    table(output_dir, "table5_cross_design_compact", rows, COMPACT_FIELDS)
    candidate_fields = [
        "trial_id",
        "design_id",
        "arm",
        "model",
        "attempt",
        "physical_run_id",
        "physical_selection",
        "metric",
        "baseline",
        "candidate",
        "relative_change_pct",
        "unit",
        "endpoint",
        "settings_sha256",
        "ledger_sha256",
    ]
    trial_fields = [
        "trial_id",
        "design_id",
        "arm",
        "model",
        "model_calls",
        "total_tokens",
        "measured_cost_usd",
        "observed_execution_wall_seconds",
        "physical_scoring_runs",
        "role_usage",
        "ledger_sha256",
    ]
    table(output_dir, "candidate_distributions_and_trajectories", candidate_rows, candidate_fields)
    table(output_dir, "trial_resource_observations", trial_rows, trial_fields)
    manifest = {
        "schema_version": "1.0",
        "kind": "EXPERIMENT_D_RECONCILED_EVIDENCE",
        "schedule": {"path": str(schedule_path.resolve()), "sha256": sha256(schedule_path)},
        "sources": sources,
        "bundles": {key: str(value.resolve()) for key, value in bundles.items()},
        "planned_trials": len(schedule["tasks"]),
        "audited_completed_trials": sum(r["audited_completed_trials"] for r in rows),
        "power_basis": "ESTIMATED_ACTIVITY_NOT_ENERGY",
        "historical_case_studies_included": False,
        "missing_metrics": "UNAVAILABLE_NOT_ZERO",
    }
    manifest_path = output_dir / "table5_inputs.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False) + "\n")
    binding = sha256(manifest_path)
    figures(output_dir, rows, candidate_rows, trial_rows, binding)
    generated = sorted(
        path for path in output_dir.iterdir() if path.suffix in {".svg", ".pdf", ".csv", ".tex"}
    )
    (output_dir / "figure_sources.json").write_text(
        json.dumps(
            {
                "table5_inputs_sha256": binding,
                "artifacts": [{"path": path.name, "sha256": sha256(path)} for path in generated],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", required=True, type=Path)
    parser.add_argument(
        "--bundle", action="append", required=True, help="design_id=results_directory"
    )
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    bundles = {}
    for argument in args.bundle:
        design, separator, value = argument.partition("=")
        if not separator or design not in DESIGNS or design in bundles:
            parser.error("Each --bundle must uniquely name design_id=results_directory")
        bundles[design] = Path(value)
    rows = reconcile(schedule_path=args.schedule, bundles=bundles, output_dir=args.output_dir)
    print(
        json.dumps(
            {
                "planned_trials": sum(r["planned_trials"] for r in rows),
                "audited_completed_trials": sum(r["audited_completed_trials"] for r in rows),
                "status": "RECONCILED_NO_EXECUTION",
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
