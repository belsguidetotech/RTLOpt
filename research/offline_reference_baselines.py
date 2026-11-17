"""Build four canonical RTLReference baseline reports using actual local OSS EDA.

This is a golden RTL baseline study, *not* a claim of routed PPA. Physical
area, setup timing, power and energy stay unavailable until matched ORFS
evidence is independently attached. Input and tool evidence are hash-bound.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path

from agents.context import load_design_context
from agents.schemas import BaselineReport
from research.extended_verification_experiment import MANIFESTS
from rtlbaseline.config import load_design
from rtlbaseline.runner import run_baseline

BENCHES = {
    "counter_12": ("counter_12_tb", "Your Design Passed"),
    "rtlopt_mac": ("rtlopt_mac_tb", "RTLRECIPE_MAC_PASS"),
    "rtlopt_alu64": ("rtlopt_alu64_tb", "RTLRECIPE_ALU64_PASS"),
    "rtlopt_fsm": ("rtlopt_fsm_tb", "RTLRECIPE_FSM_PASS"),
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(repo: Path, root: Path, timeout: int = 120) -> dict:
    if not 1 <= timeout <= 600:
        raise ValueError("Per-EDA-stage timeout outside approved bounds")
    for name in ("iverilog", "vvp", "yosys"):
        if not shutil.which(name):
            raise RuntimeError(f"Real local EDA tool missing: {name}")
    root.mkdir(parents=True, exist_ok=False)
    rows = []
    for design_id, manifest in sorted(MANIFESTS.items()):
        baseline = root / design_id
        top, marker = BENCHES[design_id]
        config = load_design(repo / manifest)
        report, path = run_baseline(
            config.manifest_path,
            testbench_top=top,
            success_marker=marker,
            output_dir=baseline,
            timeout=timeout,
        )
        BaselineReport.model_validate(report)
        context = load_design_context(config.manifest_path, path)
        status = {
            stage: report[key]["status"]
            for stage, key in (
                ("compilation", "compilation"),
                ("simulation", "functional_validation"),
                ("generic_synthesis", "generic_synthesis"),
            )
        }
        if any(value != "PASS" for value in status.values()):
            raise ValueError(f"Golden-reference EDA did not pass for {design_id}: {status}")
        if context.design_id != design_id or context.top_module != config.top_module:
            raise ValueError("Baseline design identity does not match golden manifest")
        metrics = report["generic_synthesis"].get("generic_synthesis_stats") or {}
        rows.append(
            {
                "design_id": design_id,
                "manifest": manifest,
                "golden_rtl_sha256": digest(config.rtl_files[0]),
                "baseline_report": str(path.relative_to(root)),
                "baseline_sha256": digest(path),
                "tool_stage_status": status,
                "generic_synthesis_stats": metrics,
                "physical_ppa_status": report["physical_ppa"]["status"],
                "estimated_power_status": report["power"]["status"],
                "energy_status": report["energy"]["status"],
                "note": "Real golden RTL local EDA baseline; no physical PPA was run",
            }
        )
    audit = {
        "kind": "FOUR_DESIGN_GOLDEN_REFERENCE_REAL_LOCAL_EDA_BASELINE",
        "designs": rows,
        "num_designs": len(rows),
        "physical_ppa_claims": 0,
        "independent_optimization_trials": 0,
    }
    (root / "baseline_input_audit.json").write_text(
        json.dumps(audit, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    # Table I is an offline environment/provenance table, NOT physical PPA.
    table = [
        {
            "design_id": row["design_id"],
            "dataset": "RTLLM" if row["design_id"] == "counter_12" else "RTL-OPT",
            "golden_rtl_lines": len((repo / row["manifest"]).parent.joinpath(
                "verified_counter_12.v"
                if row["design_id"] == "counter_12"
                else "alu_64bit.v"
                if row["design_id"] == "rtlopt_alu64"
                else "mac.v"
                if row["design_id"] == "rtlopt_mac"
                else "fsm.v"
            ).read_text().splitlines()),
            "generic_yosys_cells": row["generic_synthesis_stats"].get("total_cells"),
            "compilation": row["tool_stage_status"]["compilation"],
            "simulation": row["tool_stage_status"]["simulation"],
            "generic_synthesis": row["tool_stage_status"]["generic_synthesis"],
            "mapped_area_um2": "UNAVAILABLE",
            "postroute_area_um2": "UNAVAILABLE",
            "postroute_setup_wns_ns": "UNAVAILABLE",
            "postroute_power_mw": "UNAVAILABLE",
            "activity_based_energy": "UNAVAILABLE",
            "golden_rtl_sha256": row["golden_rtl_sha256"],
            "baseline_report_sha256": row["baseline_sha256"],
        }
        for row in rows
    ]
    fields = list(table[0])
    with (root / "table1_golden_reference_environment.csv").open(
        "x", encoding="utf-8", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(table)
    concise = (
        "design_id", "dataset", "golden_rtl_lines", "generic_yosys_cells",
        "compilation", "simulation", "generic_synthesis",
    )
    latex = [
        r"\\begin{tabular}{llrrrrr}",
        r"\\hline",
        " & ".join(concise).replace("_", r"\\_") + r" \\\\",
        r"\\hline",
    ]
    for record in table:
        latex.append(
            " & ".join(str(record[name]).replace("_", r"\\_") for name in concise)
            + r" \\\\"
        )
    latex.extend([r"\\hline", r"\\end{tabular}"])
    (root / "table1_golden_reference_environment.tex").write_text(
        "\n".join(latex) + "\n", encoding="utf-8"
    )
    return audit


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--timeout", type=int, default=120)
    args = p.parse_args()
    print(json.dumps(run(args.repo.resolve(), args.output, args.timeout), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
