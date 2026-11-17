"""Generate traceable DAC tables and vector figures without imputing missing results.

Inputs are frozen schedules and trial/recovery/verification evidence. No inference
or EDA is dispatched. Missing optimization outcomes remain null and are displayed
as unavailable. The installed Ghostscript tool exports vector PostScript to PDF.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import math
import shutil
import subprocess
import tempfile
import tomllib
from collections import defaultdict
from pathlib import Path
from statistics import median
from typing import Any

import yaml

ARMS = ("single_shot", "local_feedback", "physical_feedback")
DESIGNS = (
    ("counter_12", "rtllm/counter_12", "openroad_orfs.toml"),
    ("rtlopt_mac", "rtlopt/mac", "rtlopt_mac_orfs.toml"),
    ("rtlopt_alu64", "rtlopt/alu_64bit", "rtlopt_alu64_orfs.toml"),
    ("rtlopt_fsm", "rtlopt/fsm", "rtlopt_fsm_orfs.toml"),
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_object(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return obj


def wilson(successes: int, n: int) -> list[float] | None:
    """Descriptive 95% Wilson interval; no significance claim is implied."""
    if n == 0:
        return None
    z = 1.959963984540054
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [
        0.0 if successes == 0 else max(0.0, centre - half),
        1.0 if successes == n else min(1.0, centre + half),
    ]


def validate_completed_trial(
    results: Path, record: dict[str, Any], task: dict[str, Any], fingerprint: str
) -> None:
    """A terminal projection cannot replace hash-bound authoritative ledger evidence."""
    from research.collect import collect
    from research.trial_executor import TrialStore, usage

    store = TrialStore(results, task, fingerprint)
    if (
        not store.path.is_file()
        or not store.events
        or sha256(store.path) != record.get("ledger_sha256")
    ):
        raise ValueError("Completed trial lacks its matching persisted ledger hash")
    store.verify()
    observed_usage = usage(store)
    if any(record.get(key) != value for key, value in observed_usage.items()):
        raise ValueError("Completed trial usage differs from its authoritative ledger")
    attempts = record.get("attempts", [])
    if len(attempts) != task["max_attempts"]:
        raise ValueError("Completed trial does not retain every budgeted attempt")
    for index, attempt in enumerate(attempts, 1):
        generated = store.receipt(f"{index}:generate")
        if generated is None or generated.get("status") != attempt.get("generation_status"):
            raise ValueError("Completed attempt differs from generation receipt")
        if attempt.get("physical_run_id") is None:
            continue
        physical = store.receipt(f"{index}:physical")
        if physical is None or str(physical.get("run_id")) != str(attempt["physical_run_id"]):
            raise ValueError("Completed trial physical run differs from its receipt")
        proposal = Path(attempt["proposal_path"])
        recollected = collect(
            evaluation=Path(physical["evaluation_path"]),
            comparison=Path(physical["comparison_path"]),
            inference_calls=proposal.parent / "inference_calls.json",
            run_metadata=proposal.parent / "run_metadata.json",
            trial_id=f"{task['trial_id']}-a{index:02d}",
            split=task["split"],
            method=task["arm"],
        )
        if recollected.get("physical_selection") != attempt.get("physical_selection"):
            raise ValueError("Trial physical disposition differs from original evidence")
        if recollected != attempt.get("collected_evidence"):
            raise ValueError("Trial physical metrics differ from validated original evidence")
    expected_success = any(
        attempt.get("physical_selection") == "IMPROVEMENT" for attempt in attempts
    )
    if (
        record.get("confirmatory_eligible")
        and record.get("any_verified_ppa_improvement") is not expected_success
    ):
        raise ValueError("Trial success differs from its physical evidence")


def _observed_sum(rows: list[dict], key: str) -> float | int | None:
    values = [row.get(key) for row in rows]
    return sum(values) if rows and all(type(value) in (int, float) for value in values) else None


def trial_summary(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only terminal, audited, independently preregistered trials enter Success@K."""
    grouped = defaultdict(list)
    identities: set[str] = set()
    physical_runs: set[str] = set()
    for record in records:
        identity = record["trial_id"]
        if identity in identities:
            raise ValueError("Duplicate independent trial ID")
        identities.add(identity)
        for attempt in record.get("attempts", []):
            run = attempt.get("physical_run_id")
            if run is not None:
                if str(run) in physical_runs:
                    raise ValueError("Replayed physical run cannot count as independent evidence")
                physical_runs.add(str(run))
        grouped[(record["design_id"], record["arm"], record["model"])].append(record)
    rows = []
    for (design, arm, model), trials in sorted(grouped.items()):
        complete = [
            r
            for r in trials
            if r.get("status") == "COMPLETED"
            and r.get("evidence_origin") == "NEW_PREREGISTERED_TRIAL"
            and r.get("budget_audited") is True
            and r.get("feedback_lineage_audited") is True
            and isinstance(r.get("any_verified_ppa_improvement"), bool)
        ]
        successes = sum(r["any_verified_ppa_improvement"] for r in complete)
        attempts = [attempt for row in complete for attempt in row.get("attempts", [])]
        ppa = defaultdict(list)
        for attempt in attempts:
            for metric, values in (
                attempt.get("collected_evidence", {}).get("ppa_metrics", {}).items()
            ):
                value = values.get("relative_change_pct")
                if type(value) in (int, float):
                    ppa[metric].append(value)
        accepted = sum(
            a.get("formal_status") == "PROVED" and a.get("overall_status") == "VERIFIED"
            for a in attempts
        )
        observed_cost = [
            r["measured_cost_usd"]
            for r in complete
            if isinstance(r.get("measured_cost_usd"), (int, float))
        ]
        rows.append(
            {
                "design_id": design,
                "arm": arm,
                "model": model,
                "planned_trials": len(trials),
                "audited_completed_trials": len(complete),
                "blocked_not_executed": sum(
                    r.get("status") == "BLOCKED_NOT_EXECUTED" for r in trials
                ),
                "other_incomplete_trials": len(trials)
                - len(complete)
                - sum(r.get("status") == "BLOCKED_NOT_EXECUTED" for r in trials),
                "successes": successes if complete else None,
                "success_at_k": successes / len(complete) if complete else None,
                "success_at_k_95pct_wilson": wilson(successes, len(complete)),
                "model_calls": sum(r.get("model_calls", 0) for r in complete) if complete else None,
                "physical_scoring_runs": sum(r.get("physical_scoring_runs", 0) for r in complete)
                if complete
                else None,
                "median_measured_cost_usd": median(observed_cost) if observed_cost else None,
                "cost_observations": len(observed_cost),
                "total_tokens": _observed_sum(complete, "total_tokens"),
                "measured_cost_usd": _observed_sum(complete, "measured_cost_usd"),
                "candidate_attempts": len(attempts) if complete else None,
                "accepted_candidates": accepted if attempts else None,
                "candidate_acceptance_rate": accepted / len(attempts) if attempts else None,
                "candidate_acceptance_rate_definition": "formal_PROVED_and_local_VERIFIED_per_consumed_attempt",
                "repeated_or_cosmetic_candidates": sum(
                    a.get("cosmetic_repeat") is True for a in attempts
                )
                if complete
                else None,
                "observed_execution_wall_seconds": _observed_sum(
                    complete, "observed_execution_wall_seconds"
                ),
                "pareto_improvement_candidates": sum(
                    a.get("physical_selection") == "IMPROVEMENT" for a in attempts
                )
                if complete
                else None,
                "physical_tradeoff_candidates": sum(
                    a.get("physical_selection") == "TRADEOFF" for a in attempts
                )
                if complete
                else None,
                "area_median_relative_change_pct": median(ppa["final_stdcell_area_um2"])
                if ppa["final_stdcell_area_um2"]
                else None,
                "fmax_median_relative_change_pct": median(ppa["estimated_fmax_mhz"])
                if ppa["estimated_fmax_mhz"]
                else None,
                "power_median_relative_change_pct": median(ppa["estimated_power_mw"])
                if ppa["estimated_power_mw"]
                else None,
                "physical_feedback_demonstrated_trials": sum(
                    r.get("physical_feedback_demonstrated") is True for r in complete
                ),
                "status": "DESCRIPTIVE_ONLY" if complete else "NO_AUDITED_OBSERVATIONS",
            }
        )
    return rows


def recovery_summary(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse timing repetitions within a deterministic fault/strategy case."""
    groups = defaultdict(list)
    seen = set()
    for row in records:
        key = (row["fault"], row["strategy"], row["repetition"])
        if key in seen:
            raise ValueError("Duplicate recovery timing repetition")
        if row.get("synthetic") is not True:
            raise ValueError("Synthetic recovery table requires explicitly synthetic evidence")
        seen.add(key)
        groups[key[:2]].append(row)
    result = []
    for (fault, strategy), rows in sorted(groups.items()):
        accepted_terminals = {"COMPLETE_SYNTHETIC_WORKLOAD", "CORRECTNESS_REJECTED"}
        blocked_terminals = {"BLOCKED", "BLOCKED_PARTIAL_EVIDENCE"}
        if any(
            row["terminal_status"] not in accepted_terminals | blocked_terminals
            or row["completion"] is not (row["terminal_status"] in accepted_terminals)
            for row in rows
        ):
            raise ValueError("Recovery completion contradicts the terminal status")
        item = {
            "fault": fault,
            "strategy": strategy,
            "timing_repetitions": len(rows),
            "completed_or_safely_rejected": sum(row["completion"] for row in rows),
            "completed_workloads": sum(
                row["terminal_status"] == "COMPLETE_SYNTHETIC_WORKLOAD" for row in rows
            ),
            "correctness_rejections": sum(
                row["terminal_status"] == "CORRECTNESS_REJECTED" for row in rows
            ),
            "safety_blocks": sum(
                row["terminal_status"] in blocked_terminals for row in rows
            ),
            "recomputed_after_evidence_discard": sum(
                row.get("evidence_integrity") == "NEW_EVIDENCE_AFTER_DISCARD" for row in rows
            ),
            "evidence_integrity": ";".join(
                sorted({row.get("evidence_integrity", "UNKNOWN") for row in rows})
            ),
            "terminal_status": ";".join(sorted({row["terminal_status"] for row in rows})),
            "median_recovery_wall_ms": median(row["recovery_wall_seconds"] for row in rows) * 1000,
            "median_duplicated_local_gate_calls": median(
                row["duplicated_local_gate_calls"] for row in rows
            ),
            "median_duplicated_synthetic_dispatches": median(
                row["duplicated_physical_dispatches"] for row in rows
            ),
            "median_wasted_synthetic_calls": median(row["wasted_calls"] for row in rows),
            "synthetic": True,
        }
        result.append(item)
    return result


def benchmark_table(repo: Path) -> list[dict[str, Any]]:
    rows = []
    for identifier, directory, filename in DESIGNS:
        manifest = repo / "benchmarks/open_source" / directory / "design.toml"
        pins = repo / "configs/toolchains" / filename
        config = tomllib.loads(pins.read_text())
        sdc = repo / config["design"]["constraints"]
        rows.append(
            {
                "design_id": identifier,
                "top_module": config["design"]["top_module"],
                "manifest": str(manifest.relative_to(repo)),
                "manifest_sha256": sha256(manifest),
                "physical_profile": str(pins.relative_to(repo)),
                "physical_profile_sha256": sha256(pins),
                "sdc_sha256": sha256(sdc),
                "platform": config["physical"]["platform"],
                "corner": config["technology"]["corner"],
                "clock_period_ns": config["physical"]["clock_period_ns"],
                "physical_endpoint": "post_route",
                "power_basis": "DEFAULT_ACTIVITY_ESTIMATE_NOT_ENERGY",
            }
        )
    return rows


def _display(value: Any) -> str:
    if value is None:
        return "unavailable"
    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, (list, dict)):
        return json.dumps(value, sort_keys=True)
    return str(value)


def _latex(value: Any) -> str:
    replacements = {
        "\\": r"\textbackslash{}",
        "_": r"\_",
        "%": r"\%",
        "&": r"\&",
        "#": r"\#",
        "$": r"\$",
        "{": r"\{",
        "}": r"\}",
    }
    return "".join(replacements.get(c, c) for c in _display(value))


def table(output: Path, name: str, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with (output / f"{name}.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({key: _display(row.get(key)) for key in fields} for row in rows)
    lines = [r"\begin{tabular}{" + "l" * len(fields) + "}", r"\hline"]
    lines.extend([" & ".join(map(_latex, fields)) + r" \\", r"\hline"])
    lines.extend(" & ".join(_latex(row.get(key)) for key in fields) + r" \\" for row in rows)
    lines.extend([r"\hline", r"\end{tabular}"])
    (output / f"{name}.tex").write_text("\n".join(lines) + "\n")


class VectorFigure:
    """Small vector scene exported to SVG and PDF through installed Ghostscript."""

    def __init__(self, title: str, subtitle: str):
        self.width, self.height = 720, 420
        self.svg = []
        self.ps = []
        self.text(28, 34, title, 19)
        self.text(28, 58, subtitle, 11)

    def text(self, x: float, y: float, text: str, size: float = 12):
        self.svg.append(
            f'<text x="{x}" y="{y}" font-family="Helvetica,Arial,sans-serif" '
            f'font-size="{size}" fill="#162332">{html.escape(text)}</text>'
        )
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        self.ps.append(
            f"/Helvetica findfont {size} scalefont setfont "
            f"0.086 0.137 0.196 setrgbcolor {x} {self.height - y} moveto ({escaped}) show"
        )

    def rect(self, x: float, y: float, width: float, height: float, color="#376d9b"):
        self.svg.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="{color}"/>')
        rgb = " ".join(str(int(color[i : i + 2], 16) / 255) for i in (1, 3, 5))
        self.ps.append(
            f"{rgb} setrgbcolor newpath {x} {self.height - y - height} moveto "
            f"{width} 0 rlineto 0 {height} rlineto {-width} 0 rlineto closepath fill"
        )

    def line(self, x: float, y: float, end_x: float, end_y: float):
        self.svg.append(
            f'<line x1="{x}" y1="{y}" x2="{end_x}" y2="{end_y}" '
            'stroke="#687989" stroke-width="1.2"/>'
        )
        self.ps.append(
            f"0.408 0.475 0.537 setrgbcolor 1.2 setlinewidth newpath "
            f"{x} {self.height - y} moveto {end_x} {self.height - end_y} lineto stroke"
        )

    def save(self, output: Path, name: str) -> None:
        gs = shutil.which("gs")
        if gs is None:
            raise RuntimeError("Vector PDF export requires the installed Ghostscript executable")
        (output / f"{name}.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="720" height="420" '
            'viewBox="0 0 720 420"><rect width="720" height="420" fill="white"/>'
            + "".join(self.svg)
            + "</svg>\n"
        )
        with tempfile.TemporaryDirectory(prefix="rtlrecipe-figure-") as directory:
            source = Path(directory) / "figure.ps"
            source.write_text(
                "%!PS-Adobe-3.0\n%%BoundingBox: 0 0 720 420\n"
                "<< /PageSize [720 420] >> setpagedevice\n" + "\n".join(self.ps) + "\nshowpage\n"
            )
            subprocess.run(
                [
                    gs,
                    "-q",
                    "-dSAFER",
                    "-dBATCH",
                    "-dNOPAUSE",
                    "-sDEVICE=pdfwrite",
                    "-dAutoRotatePages=/None",
                    "-dOmitInfoDate=true",
                    "-dOmitID=true",
                    "-dOmitXMP=true",
                    f"-sOutputFile={output / (name + '.pdf')}",
                    str(source),
                ],
                check=True,
                capture_output=True,
                timeout=30,
            )


def figures(output: Path, trials: list[dict], recovery: list[dict]) -> None:
    architecture = VectorFigure(
        "RTLRecipe workflow", "Architecture; this figure is not a measured result"
    )
    for x, title, detail in (
        (28, "Designer", "Isolated RTL candidate"),
        (204, "Evaluator", "Independent frozen gates"),
        (380, "Learner", "Validated evidence only"),
        (556, "Coordinator", "Bounded next decision"),
    ):
        architecture.rect(x, 115, 150, 64, "#e6edf4")
        architecture.text(x + 8, 140, title, 14)
        architecture.text(x + 8, 162, detail, 9)
        if x < 556:
            architecture.line(x + 150, 147, x + 176, 147)
    architecture.rect(135, 250, 450, 70, "#edf3e8")
    architecture.text(152, 279, "Persistent append-only ledger + content-bound evidence", 12)
    architecture.text(
        152, 302, "Plans / inference events / RTL / verification / paired routed PPA", 10
    )
    for x in (103, 279, 455, 631):
        architecture.line(x, 180, x, 218)
        architecture.line(x, 218, 360, 250)
    architecture.text(
        30, 374, "Physical feedback reaches the next proposal only in the physical arm.", 11
    )
    architecture.save(output, "figure1_workflow")

    budget = VectorFigure(
        "Verified improvements versus budget",
        "Independent new trials; missing measurements are not zero success",
    )
    observed = [r for r in trial_summary(trials) if r["audited_completed_trials"]]
    if observed:
        maximum = max(r["model_calls"] or 0 for r in observed) or 1
        for index, row in enumerate(observed[:6]):
            y = 110 + index * 42
            budget.text(28, y, f"{row['design_id']} / {row['arm']}", 10)
            budget.rect(270, y - 14, 360 * (row["model_calls"] or 0) / maximum, 20)
            budget.text(
                280, y, f"calls={row['model_calls']}; Success@K={row['success_at_k']:.3g}", 10
            )
        budget.text(28, 392, "Widths: measured model calls per arm; no significance claim.", 11)
    else:
        budget.text(60, 170, "No audited completed independent optimization trials", 17)
        budget.text(60, 205, "Inference and routed scoring require approved resources.", 13)
        budget.text(
            60, 240, "Success@K, model-call curves and confidence intervals: unavailable", 12
        )
    budget.save(output, "figure2_improvements_budget")

    overhead = VectorFigure(
        "Stateful recovery overhead",
        "Synthetic fault-injection microbenchmark; no model or hardware measurements",
    )
    groups = defaultdict(list)
    for row in recovery:
        value = row.get("recovery_wall_seconds")
        if isinstance(value, (int, float)) and value >= 0:
            groups[(row["fault"], row["strategy"])].append(value * 1000)
    if groups:
        values = {key: median(times) for key, times in groups.items()}
        maximum = max(values.values()) or 1
        overhead.rect(28, 78, 12, 8)
        overhead.text(46, 86, "stateful", 10)
        overhead.rect(130, 78, 12, 8, "#a26435")
        overhead.text(148, 86, "stateless", 10)
        overhead.text(250, 86, "Median recovery wall time (ms); paired fault cases", 10)
        for index, fault in enumerate(sorted({key[0] for key in values})):
            y = 117 + index * 23
            overhead.text(28, y + 2, fault.replace("_", " "), 9)
            for strategy, dy, color in (("stateful", -8, "#376d9b"), ("stateless", 1, "#a26435")):
                value = values[(fault, strategy)]
                overhead.rect(250, y + dy, 320 * value / maximum, 7, color)
            overhead.text(
                590,
                y + 2,
                f"{values[(fault, 'stateful')]:.3g} / {values[(fault, 'stateless')]:.3g}",
                9,
            )
        overhead.text(
            28,
            391,
            "Timing repeats per case/strategy; synthetic callbacks, not EDA runtime.",
            10,
        )
    else:
        overhead.text(60, 190, "No executed recovery microbenchmark evidence", 16)
    overhead.save(output, "figure3_recovery_overhead")

    trajectory = VectorFigure(
        "Per-design post-route PPA trajectories",
        "Matched metrics only; no aggregation of absolute metrics across designs",
    )
    for index, (design, _, _) in enumerate(DESIGNS):
        x = 35 + index % 2 * 350
        y = 115 + index // 2 * 145
        trajectory.rect(x, y, 320, 110, "#eef2f5")
        trajectory.text(x + 12, y + 28, design, 14)
        trajectory.text(x + 12, y + 57, "No newly measured paired post-route trajectory", 10)
        trajectory.text(x + 12, y + 81, "Area / timing / power deltas: unavailable", 10)
    trajectory.save(output, "figure4_ppa_trajectories")


def _evidence_rows(results: Path, family: str) -> tuple[list[dict], list[Path], list[dict]]:
    paths = sorted((results / "raw" / family).glob("*.json"))
    documents = [read_object(path) for path in paths]
    for path, document in zip(paths, documents, strict=True):
        if document.get("preregistration_sha256") is not None:
            preregistration = path.parent / "plan.json"
            if (
                not preregistration.is_file()
                or sha256(preregistration) != document["preregistration_sha256"]
            ):
                raise ValueError("Raw experiment preregistration hash mismatch")
        for record in document.get("records", []):
            for reference in record.get("evidence", []):
                supplied = Path(reference["path"])
                target = path.parent / supplied
                if (
                    supplied.is_absolute()
                    or ".." in supplied.parts
                    or target.is_symlink()
                    or not target.resolve().is_relative_to(path.parent.resolve())
                    or not target.is_file()
                    or sha256(target) != reference.get("sha256")
                ):
                    raise ValueError("Missing, unsafe or tampered raw evidence reference")
    rows = []
    for document in documents:
        coverage = document.get("summary", {}).get("coverage")
        if family == "verification" and isinstance(coverage, dict):
            rows.extend({"check_id": name, **value} for name, value in sorted(coverage.items()))
            continue
        source = document.get("rows", document.get("checks", []))
        if isinstance(source, list):
            rows.extend(item for item in source if isinstance(item, dict))
    return rows, paths, documents


def generate(*, repo: Path, results: Path, schedule_path: Path) -> dict[str, Any]:
    """Create descriptive artifacts using observed inputs and explicit missingness."""
    schedule = read_object(schedule_path)
    expected_hash = hashlib.sha256(
        json.dumps(
            schedule["immutable_inputs"], sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()
    if schedule.get("kind") != "RTLOPT_RESEARCH_SCHEDULE" or expected_hash != schedule.get(
        "input_fingerprint_sha256"
    ):
        raise ValueError("Report schedule does not match frozen input fingerprint")
    trials_paths = sorted((results / "trials").glob("*.json"))
    trials = [read_object(path) for path in trials_paths]
    tasks = {task["trial_id"]: task for task in schedule["tasks"]}
    if len(tasks) != len(schedule["tasks"]):
        raise ValueError("Duplicate scheduled trial identity")
    for record in trials:
        task = tasks.get(record.get("trial_id"))
        if task is None or any(
            record.get(key) != task.get(key)
            for key in ("design_id", "arm", "model", "seed_requested")
        ):
            raise ValueError("Trial record does not match its preregistered schedule")
        if record.get("status") == "COMPLETED":
            validate_completed_trial(results, record, task, schedule["input_fingerprint_sha256"])
    summaries = trial_summary(trials)
    recovery, recovery_paths, recovery_docs = _evidence_rows(results, "recovery")
    verification, verification_paths, verification_docs = _evidence_rows(results, "verification")
    protocol_path = repo / "research/protocols/rtlrecipe_8families_14checks.yaml"
    if verification:
        protocol = yaml.safe_load(protocol_path.read_text())
        inventory = {
            check["id"]: {"family": family["name"], "check_name": check["name"]}
            for family in protocol["families"]
            for check in family["checks"]
        }
        if len(inventory) != 14 or {row["check_id"] for row in verification} != set(inventory):
            raise ValueError(
                "Measured coverage does not match the authoritative fourteen-check inventory"
            )
        for document in verification_docs:
            if document.get("protocol_sha256") not in (None, sha256(protocol_path)):
                raise ValueError("Verification evidence binds a different protocol hash")
        verification = [{**row, **inventory[row["check_id"]]} for row in verification]
    for directory in ("tables", "figures", "summaries", "reports", "manifests"):
        (results / directory).mkdir(parents=True, exist_ok=True)
    table_dir = results / "tables"
    configurations = benchmark_table(repo)
    table(
        table_dir,
        "table1_benchmark_configuration",
        configurations,
        [
            "design_id",
            "top_module",
            "platform",
            "corner",
            "clock_period_ns",
            "physical_endpoint",
            "power_basis",
        ],
    )
    table(
        table_dir,
        "table2_optimization_ablation",
        summaries,
        [
            "design_id",
            "arm",
            "planned_trials",
            "audited_completed_trials",
            "blocked_not_executed",
            "successes",
            "success_at_k",
            "model_calls",
            "physical_scoring_runs",
            "median_measured_cost_usd",
            "total_tokens",
            "measured_cost_usd",
            "candidate_attempts",
            "accepted_candidates",
            "candidate_acceptance_rate",
            "candidate_acceptance_rate_definition",
            "repeated_or_cosmetic_candidates",
            "observed_execution_wall_seconds",
            "pareto_improvement_candidates",
            "physical_tradeoff_candidates",
            "area_median_relative_change_pct",
            "fmax_median_relative_change_pct",
            "power_median_relative_change_pct",
            "status",
        ],
    )
    table(
        table_dir,
        "table3_stateful_recovery",
        recovery_summary(recovery),
        [
            "fault",
            "strategy",
            "timing_repetitions",
            "completed_or_safely_rejected",
            "completed_workloads",
            "correctness_rejections",
            "safety_blocks",
            "recomputed_after_evidence_discard",
            "evidence_integrity",
            "terminal_status",
            "median_recovery_wall_ms",
            "median_duplicated_local_gate_calls",
            "median_duplicated_synthetic_dispatches",
            "median_wasted_synthetic_calls",
            "synthetic",
        ],
    )
    table(
        table_dir,
        "table4_verification_coverage",
        verification,
        [
            "check_id",
            "family",
            "check_name",
            "applicable",
            "pass",
            "fail",
            "not_run",
            "unavailable",
            "not_applicable",
        ],
    )
    check_claims = []
    for row in verification:
        executed = row.get("pass", 0) + row.get("fail", 0)
        check_claims.append(
            {
                "check_id": row["check_id"],
                "check_name": row["check_name"],
                "passed_cases": row.get("pass", 0),
                "failed_cases": row.get("fail", 0),
                "not_run_cases": row.get("not_run", 0),
                "unavailable_cases": row.get("unavailable", 0),
                "support_status": "NO_EXECUTED_EVIDENCE"
                if not executed
                else "EXECUTED_CASE_EVIDENCE_ONLY",
                "evidence": "raw/verification/verification.json; exact protocol inventory",
            }
        )
    table(
        results / "reports",
        "check_claim_to_evidence",
        check_claims,
        [
            "check_id",
            "check_name",
            "passed_cases",
            "failed_cases",
            "not_run_cases",
            "unavailable_cases",
            "support_status",
            "evidence",
        ],
    )
    figures(results / "figures", trials, recovery)
    mermaid = """flowchart LR
    Plan[Immutable preregistered plan] --> Coordinator
    Coordinator --> Designer[Designer: isolated candidate]
    Designer --> Evaluator[Evaluator: independent frozen gates]
    Evaluator --> Learner[Learner: validated evidence]
    Learner --> Coordinator[Coordinator: bounded next proposal]
    Evaluator --> Routed[Paired post-route scoring]
    Routed -->|physical arm only| Learner
    Plan --> Ledger[(Append-only trial ledger and content-bound evidence)]
    Designer --> Ledger
    Evaluator --> Ledger
    Routed --> Ledger
    Learner --> Ledger
"""
    (results / "figures/figure1_workflow.mmd").write_text(mermaid)
    statistical = {
        "schema_version": "1.0",
        "kind": "DAC_DESCRIPTIVE_STATISTICAL_SUMMARY",
        "statistical_unit": "independent preregistered trial, not candidate or physical replay",
        "trial_groups": summaries,
        "new_trials_with_audited_terminal_outcomes": sum(
            r["audited_completed_trials"] for r in summaries
        ),
        "recovery_rows": len(recovery),
        "recovery_evidence_kind": "SYNTHETIC_FAULT_INJECTION_NOT_HARDWARE",
        "verification_rows": len(verification),
        "verification_status_counts": {
            status: sum(row.get(status, 0) for row in verification)
            for status in (
                "pass",
                "fail",
                "not_run",
                "unavailable",
                "not_applicable",
            )
        },
        "verification_experiment_summaries": [
            document.get("summary", {}) for document in verification_docs
        ],
        "significance_tests": "NOT_PERFORMED",
        "paired_optimization_comparisons": "UNAVAILABLE_WITHOUT_COMPLETED_MATCHED_SEEDS",
        "historical_pilot_records_in_confirmatory_denominator": 0,
        "limitations": [
            "Blocked or unexecuted trials have null optimization outcomes; they are not failed optimizations.",
            "Descriptive Wilson intervals require audited completed independent trials.",
            "Synthetic recovery case timings measure local software operations, not EDA or paid calls.",
            "Protocol checks unavailable on this host cannot support complete-gate performance claims.",
        ],
    }
    (results / "summaries/statistical_summary.json").write_text(
        json.dumps(statistical, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    (results / "summaries/benchmark_configuration.json").write_text(
        json.dumps(configurations, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    source_paths = [
        schedule_path,
        Path(__file__).resolve(),
        *trials_paths,
        *recovery_paths,
        *verification_paths,
    ]
    budget_path = results / "manifests/budget.json"
    if budget_path.is_file():
        source_paths.append(budget_path)
    if protocol_path.is_file():
        source_paths.append(protocol_path)
    readiness = results / "manifests/readiness.json"
    if readiness.is_file():
        source_paths.append(readiness)
    sources = [
        {
            "path": str(path.relative_to(repo)) if path.is_relative_to(repo) else str(path),
            "sha256": sha256(path),
        }
        for path in source_paths
    ]
    (results / "manifests/report_inputs.json").write_text(
        json.dumps(
            {"schema_version": "1.0", "kind": "REPORT_INPUT_REFERENCES", "inputs": sources},
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    _reports(results, statistical, schedule, recovery_docs, verification_docs)
    return statistical


def _reports(
    results: Path, summary: dict, schedule: dict, recovery: list, verification: list
) -> None:
    complete = summary["new_trials_with_audited_terminal_outcomes"]
    n_planned = sum(row["planned_trials"] for row in summary["trial_groups"])
    from research.trial_executor import budget_manifest

    budget_path = results / "manifests/budget.json"
    budget = read_object(budget_path) if budget_path.is_file() else budget_manifest(schedule)
    models = ", ".join(f"`{model}`" for model in schedule["immutable_inputs"]["models"])
    extra_limitations = []
    for document in [*recovery, *verification]:
        extra_limitations.extend(document.get("limitations", []))
        extra_limitations.extend(document.get("summary", {}).get("limitations", []))
    report = f"""# RTLRecipe DAC experimental evidence report

This bundle separates newly preregistered optimization trials, executed synthetic
recovery tests, executed local RTL mutation checks, and unexecuted work.
Architecture diagrams and generated plots do not establish experimental completion.

## Evidence status

- Newly planned independent pilot trials: **{n_planned}**.
- Audited completed independent optimization trials: **{complete}**.
- Recorded synthetic recovery case/strategy rows: **{summary["recovery_rows"]}**.
- Recorded verification check rows: **{summary["verification_rows"]}**.
- Historical pilot observations included in new-trial statistics: **0**.
- Optimization significance tests: **not performed**.

See `../summaries/statistical_summary.json` for null-valued unavailable outcomes,
trial group sizes and verification statuses. Each table and figure is derived from
hash-listed source evidence in `../manifests/report_inputs.json`.

## Experiments A and D: optimization and generalization

The Counter12 pilot preregisters three arms, one requested independent seed per
arm, and two candidate attempts per trial. The single-shot arm receives no
feedback on either attempt; local feedback is restricted to independently verified
pre-layout evidence; only the physical arm may receive validated routed feedback.
All arms receive equal attempt and physical-scoring allocations.

No audited newly completed optimization trial is currently available in this
bundle. Success@K, acceptance rates, PPA deltas, Pareto outcomes, measured inference
cost, confidence intervals and paired optimization comparisons are unavailable.
They must not be read as zero-valued experimental results. Figure 2 marks this
missingness explicitly. Figure 4 records the absence of new per-design routed
trajectories. Counter12, MAC, ALU64 and FSM configurations are listed separately in
Table 1; their absolute PPA metrics are never pooled.

The pilot ceiling is {budget["max_model_calls"]} model calls,
{budget["max_total_allocated_tokens"]} allocated total tokens (including a
{budget["max_output_token_allocation"]} output-token ceiling), and
{budget["max_paired_physical_runs"]} paired physical runs (up to
{budget["max_physical_implementations"]} baseline and candidate implementations). Estimated monetary cost is unavailable until
pricing and runner quota are confirmed. The exact preregistered model is
{models}, pinned to the configured provider; it is not silently
substituted. Hosted seed requests do not guarantee deterministic inference.
The operator explicitly selected **offline-only execution** for this run.
No credential access, live model calls or remote PPA dispatch was authorized or performed.
Live inference and remote physical execution remain unexecuted.

## Experiment B: stateful recovery

Table 3 contains only executed deterministic synthetic fault-injection rows.
The strategy comparison exercises state/evidence recovery with local software
operations; duplicated EDA work and wasted model calls are explicitly synthetic
operation counts, not measurements of real synthesis, routing, or paid inference.
Wall time is measured on the executing host and depends on filesystem/cache state.
A safely blocked missing/tampered/ambiguous outcome is not silently labeled a
completed task. Figure 3 visualizes measured local recovery latency per strategy.
These paired injected scenarios are not independent optimization trials and do
not support claims about industrial EDA recovery speedups.

## Experiment C: holistic verification

Table 4 preserves applicability and the exact PASS, FAIL, NOT_RUN,
UNAVAILABLE and NOT_APPLICABLE status vocabulary.
Mutation and candidate checks use the existing verification adapters, rather than
changing reference behavior to make mutants pass. An unavailable or unexecuted
formal check is never a proof. The operator-supplied eight-family/fourteen-check protocol is versioned in
`research/protocols/rtlrecipe_8families_14checks.yaml`. Table 4 follows that exact
inventory; unsupported checks are explicitly unavailable or not run. The per-check
`check_claim_to_evidence.csv` lists all fourteen checks and observed support.
`observed_execution_wall_seconds` includes inference and orchestration; it is not
labeled as EDA-only runtime. Detection and false
acceptance must be interpreted only for checks actually executed and cases with
known mutant labels. Unavailable physical/formal measurements remain unavailable.

## Statistics and limitations

The statistical unit for A/D is an independent preregistered trial; candidates,
replayed physical artifacts, and historical pilots cannot inflate sample size.
Blocked/unexecuted trials are reported separately from executed failures. With no
completed live pilot trials, there is no support for success-rate or significance
claims. Future descriptive Wilson intervals are available only for audited
terminal trial outcomes; paired comparisons require matched completed seeds.
No significance test has been performed.

Additional source limitations:
"""
    for document in verification:
        observed = document.get("summary", {})
        if "known_faulty_cases" in observed:
            report += (
                "\nExecuted mutation findings: "
                f"{observed['known_faulty_cases']} known faulty cases; "
                f"{observed.get('weak_false_acceptances')} false acceptance(s) by weaker "
                f"screening; {observed.get('weak_detected_faults')} detected faults. "
                f"Weak checks took {observed.get('weak_elapsed_seconds')} s and additional "
                f"checks took {observed.get('additional_gate_elapsed_seconds')} s. "
                "Complete-gate false acceptance remains unavailable when required formal/physical "
                "checks did not execute. These are deterministic case outcomes, not trial success rates.\n\n"
            )
    report += "\n".join(f"- {item}" for item in dict.fromkeys(extra_limitations))
    report += "\n\nSee `incomplete_experiments.md`, `claim_to_evidence.csv`, and `reproduction_runbook.md`.\n"
    (results / "reports/experiment_report.md").write_text(report)
    incomplete = """# Incomplete and blocked experiments

| Experiment | Status | Remaining evidence |
| --- | --- | --- |
| A: agentic ablation | BLOCKED_NOT_EXECUTED | Approved inference and runner resources; matching baseline; formal proof; paired routed evidence; feedback-to-next-proposal lineage |
| B: recovery | SYNTHETIC_OFFLINE_SCOPE_ONLY | Real interrupted synthesis/physical jobs and inference failures under approved bounded resources |
| C: holistic verification | PARTIAL_LOCAL_MEASUREMENTS | Available formal/physical tools, assertions/coverage, DRC, switching and energy resources |
| D: generalization | READINESS_AUDIT_ONLY | Independent matched trials and comparable paired PPA evidence per each of four designs |
| Live-data trajectory figure adapter | IMPLEMENTATION_PENDING | Figure 4 currently marks missing offline evidence; future measured trajectories need a dedicated plotting adapter |

Three independent seeds across all validated designs must be preregistered in a
new immutable plan after validating the smallest live pilot. Earlier historical
pilot records remain separate and cannot be relabeled as new trials.
"""
    (results / "reports/incomplete_experiments.md").write_text(incomplete)
    claims = [
        {
            "claim": "Agentic workflow improves non-regressing routed PPA",
            "experiment": "A",
            "evidence": "trials/*.json; tables/table2_optimization_ablation.csv",
            "status": "UNSUPPORTED_PENDING_LIVE_TRIALS",
        },
        {
            "claim": "Persistent state reduces duplicated work after injected failures",
            "experiment": "B",
            "evidence": "raw/recovery/recovery.json; tables/table3_stateful_recovery.csv",
            "status": "SYNTHETIC_OFFLINE_SCOPE_ONLY",
        },
        {
            "claim": "Holistic gates detect invalid RTL beyond weaker screening",
            "experiment": "C",
            "evidence": "raw/verification; tables/table4_verification_coverage.csv",
            "status": "LOCAL_CHECKS_ONLY_FULL_GATES_UNAVAILABLE",
        },
        {
            "claim": "Optimization generalizes across Counter12, MAC, ALU64 and FSM",
            "experiment": "D",
            "evidence": "manifests/readiness.json; tables/table1_benchmark_configuration.csv",
            "status": "UNSUPPORTED_PENDING_PER_DESIGN_TRIALS",
        },
    ]
    table(
        results / "reports",
        "claim_to_evidence",
        claims,
        ["claim", "experiment", "evidence", "status"],
    )
    runbook = """# Experiment reproduction runbook

Use the locked RTLOpt environment and unchanged benchmark/physical inputs. No
command below installs dependencies or reads/displays credentials. The `--active
--no-sync` flags select the pre-existing environment on this development host.

```bash
uv run --active --no-sync ruff check .
uv run --active --no-sync ruff format --check .
uv run --active --no-sync python -m pytest -v
uv run --active --no-sync python -m research.trial_executor \\
  --plan configs/experiments/dac_counter12_pilot_v1.toml \\
  --output-dir research/results/dac --dry-run --resume
```

Dry-run preregisters/validates the frozen plan and resource ceiling without
inference or EDA dispatch. Its blocked trial records are not optimization results.

The operator authorized offline work only in this run. The following live-execution
commands are future instructions and are **not currently authorized**.
Before `--execute`, resolve the reported baseline/toolchain readiness and obtain
explicit spending/runner approval for the displayed maximum. Supply approved
resources through the executor's `--resources` interface, inspect its `--help`
for flags. The resource schema is documented by
`research/protocols/execution_resources.example.toml` (all authorizations default
false; never place credential values there). Then execute or resume the same
immutable plan:

```bash
uv run --active --no-sync python -m research.trial_executor \\
  --plan configs/experiments/dac_counter12_pilot_v1.toml \\
  --output-dir <new-live-results-directory> --execute --resources <approved-resources.toml>
uv run --active --no-sync python -m research.trial_executor \\
  --plan configs/experiments/dac_counter12_pilot_v1.toml \\
  --output-dir <same-live-results-directory> --execute --resume \\
  --resources <approved-resources.toml>
```

Run the authorized offline fault injection and local RTL mutation experiments in a
fresh directory to preserve existing immutable observations:

```bash
uv run --active --no-sync python -m research.recovery_experiment \
  --output <fresh-results>/raw/recovery/recovery.json --repetitions 3
uv run --active --no-sync python -m research.verification_experiment \
  --repo . --output <fresh-results>/raw/verification --execute
```

The verification command executes local Icarus/Yosys gates only; it does not
launch remote scoring. Its missing formal/physical tools remain unavailable.
Keep raw run directories outside Git; commit only source-bound lightweight records
and raw evidence references. Never edit a frozen plan to accommodate an outcome.

Regenerate the descriptive tables/figures with:

```bash
uv run --active --no-sync python -m research.dac_report \\
  --repo . --results research/results/dac \\
  --schedule research/results/dac/manifests/pilot_schedule.json
```

Ghostscript (`gs`) is required for vector PDF export; SVG output remains vector.
No plotting-library dependency is added. Inspect all four figures and ensure
unavailable panels are not presented as measured optimization outcomes. The
report generator overwrites derived files only; authoritative raw evidence,
trial records and plans remain its read-only inputs. `report_inputs.json` lists
exact source checksums. Do not combine old pilot attempts into new-trial cohorts.
"""
    (results / "reports/reproduction_runbook.md").write_text(runbook)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--schedule", type=Path, required=True)
    args = parser.parse_args()
    summary = generate(
        repo=args.repo.resolve(),
        results=args.results.resolve(),
        schedule_path=args.schedule.resolve(),
    )
    print(
        json.dumps(
            {
                "audited_completed_trials": summary["new_trials_with_audited_terminal_outcomes"],
                "recovery_rows": summary["recovery_rows"],
                "verification_rows": summary["verification_rows"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
