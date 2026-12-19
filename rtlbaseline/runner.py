"""Run RTL baseline stages and save one reproducible JSON report.

Usage from RTLOpt root:
    uv run python -m rtlbaseline.runner \\
      benchmarks/open_source/rtllm/counter_12/design.toml \\
      --testbench-top counter_12_tb \\
      --success-marker 'Your Design Passed' \\
      --liberty ../OpenROAD-flow-scripts/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
"""

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from rtlbaseline.backends.base import get_tool_version, run_tool, sha256_file
from rtlbaseline.backends.openroad import parse_openroad_artifact
from rtlbaseline.config import DesignConfig, load_design
from rtlbaseline.reports import build_baseline_report, write_baseline_report
from rtlbaseline.stages.compile import compile_rtl
from rtlbaseline.stages.simulation import simulate_rtl
from rtlbaseline.stages.synthesis import synthesize_generic


def _yosys_path(path: Path) -> str:
    """Quote a full path in a Yosys command script."""
    value = str(path.resolve())
    if "\n" in value or "\r" in value:
        raise ValueError("Newlines in file paths are not supported by Yosys")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _mapping_statistics(netlist_path: Path, yosys_log: Path, top: str) -> dict:
    """Read mapped cell types from JSON and Liberty area from Yosys stat."""
    netlist = json.loads(netlist_path.read_text(encoding="utf-8"))
    cells = netlist["modules"][top]["cells"]
    if not isinstance(cells, dict):
        raise ValueError("Missing mapped cell dictionary")
    counts = Counter(cell["type"] for cell in cells.values())
    if any(cell_type.startswith("$") for cell_type in counts):
        raise ValueError("Netlist still contains generic/unmapped cell types")

    log_text = yosys_log.read_text(encoding="utf-8", errors="replace")
    area_matches = re.findall(
        r"Chip area for module\s+[^\n]+?:\s*([0-9]+(?:\.[0-9]+)?)",
        log_text,
    )
    if not area_matches:
        raise ValueError("Yosys did not provide a Liberty chip-area statistic")
    cell_area = float(area_matches[-1])
    if not math.isfinite(cell_area) or cell_area <= 0:
        raise ValueError("Invalid technology-mapped cell area")

    sequential_area_matches = re.findall(
        r"of which used for sequential elements:\s*([0-9]+(?:\.[0-9]+)?)",
        log_text,
    )
    return {
        "mapped_cell_count": sum(counts.values()),
        "cells_by_type": dict(sorted(counts.items())),
        "standard_cell_area_um2": cell_area,
        "sequential_cell_area_um2": (
            float(sequential_area_matches[-1]) if sequential_area_matches else None
        ),
    }


def synthesize_mapped(
    config: DesignConfig,
    *,
    liberty: str | Path,
    log_dir: str | Path,
    timeout: float = 300,
    working_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Perform pre-layout Liberty mapping; do not label it physical PPA."""
    lib = Path(liberty).resolve(strict=True)
    workdir = (
        Path(working_dir).resolve(strict=True)
        if working_dir is not None
        else config.manifest_path.parent
    )
    output_dir = Path(log_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    script_file = output_dir / "technology_mapping.ys"
    netlist_file = output_dir / "mapped_netlist.json"
    netlist_file.unlink(missing_ok=True)

    sources = " ".join(_yosys_path(path) for path in config.rtl_files)
    script_file.write_text(
        "\n".join(
            [
                f"read_liberty -lib {_yosys_path(lib)}",
                f"read_verilog -sv {sources}",
                f"hierarchy -check -top {config.top_module}",
                f"synth -flatten -top {config.top_module}",
                f"dfflibmap -liberty {_yosys_path(lib)}",
                f"abc -liberty {_yosys_path(lib)}",
                "clean",
                "check -assert",
                f"write_json {_yosys_path(netlist_file)}",
                f"stat -liberty {_yosys_path(lib)}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    execution = run_tool(
        ["yosys", "-s", str(script_file)],
        cwd=workdir,
        log_dir=output_dir,
        name="technology_mapping",
        timeout=timeout,
    )
    result = {
        "status": execution.status,
        "method": "Yosys and ABC Liberty technology mapping (pre-layout)",
        "tool_version": get_tool_version(["yosys", "-V"], cwd=workdir),
        "liberty": {"path": str(lib), "sha256": sha256_file(lib)},
        "rtl_files": [{"path": str(p), "sha256": sha256_file(p)} for p in config.rtl_files],
        "synthesis_script": {"path": str(script_file), "sha256": sha256_file(script_file)},
        "execution": execution.to_dict(),
        "netlist": None,
        "statistics": None,
        "error": None,
    }
    if execution.status != "PASS":
        return result
    try:
        stats = _mapping_statistics(netlist_file, Path(execution.log_file), config.top_module)
        result["statistics"] = stats
        result["netlist"] = {"path": str(netlist_file), "sha256": sha256_file(netlist_file)}
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        result["status"] = "ERROR"
        result["error"] = f"Could not verify technology mapping output: {exc}"
    return result


def run_baseline(
    manifest: str | Path,
    *,
    testbench_top: str,
    success_marker: str,
    output_dir: str | Path | None = None,
    liberty: str | Path | None = None,
    timeout: float = 300,
    physical_artifact: str | Path | None = None,
    physical_run_id: str | None = None,
    physical_commit_sha: str | None = None,
    physical_image: str | None = None,
) -> tuple[dict[str, Any], Path]:
    """Execute existing stages and write a structured baseline report."""
    config = load_design(manifest)
    if config.bundle is not None and (liberty is not None or physical_artifact is not None):
        raise ValueError("Bundle mapping and physical evaluation are not implemented")
    destination = (
        Path(output_dir)
        if output_dir is not None
        else Path("reports/baselines") / config.source.lower() / config.design_id
    ).resolve()
    destination.mkdir(parents=True, exist_ok=True)

    compilation = compile_rtl(config, log_dir=destination, timeout=timeout)
    simulation = simulate_rtl(
        config,
        testbench_top=testbench_top,
        success_marker=success_marker,
        log_dir=destination,
        timeout=timeout,
    )
    synthesis = synthesize_generic(config, log_dir=destination, timeout=timeout)
    mapping = (
        synthesize_mapped(config, liberty=liberty, log_dir=destination, timeout=timeout)
        if liberty is not None
        else None
    )
    physical_evaluation = (
        parse_openroad_artifact(
            physical_artifact,
            top_module=config.top_module,
            design_nickname=config.design_id,
            run_id=physical_run_id,
            source_commit_sha=physical_commit_sha,
            container_image=physical_image,
        )
        if physical_artifact is not None
        else None
    )

    report = build_baseline_report(
        config,
        compilation=compilation,
        simulation=simulation,
        synthesis=synthesis,
        technology_mapping=mapping,
        physical_evaluation=physical_evaluation,
    )
    path = write_baseline_report(report, destination / "baseline_report.json")
    return report, path


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate an RTL reference baseline")
    parser.add_argument("manifest", help="Path to design.toml")
    parser.add_argument("--testbench-top", required=True)
    parser.add_argument("--success-marker", required=True)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--liberty", default=None, help="Optional Liberty file for mapped area")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument(
        "--physical-artifact",
        default=None,
        help="Directory containing extracted OpenROAD GitHub Actions artifact",
    )
    parser.add_argument("--physical-run-id", default=None)
    parser.add_argument("--physical-commit-sha", default=None)
    parser.add_argument("--physical-image", default=None)
    args = parser.parse_args()

    report, path = run_baseline(
        args.manifest,
        testbench_top=args.testbench_top,
        success_marker=args.success_marker,
        output_dir=args.output_dir,
        liberty=args.liberty,
        timeout=args.timeout,
        physical_artifact=args.physical_artifact,
        physical_run_id=args.physical_run_id,
        physical_commit_sha=args.physical_commit_sha,
        physical_image=args.physical_image,
    )
    generic_stats = report["generic_synthesis"].get("generic_synthesis_stats") or {}
    mapped_stats = report["technology_mapping"].get("statistics") or {}
    print(f"Report: {path}")
    print(f"Overall: {report['overall_status']}")
    print(f"Compilation: {report['compilation']['status']}")
    print(f"Functional simulation: {report['functional_validation']['status']}")
    print(f"Generic synthesis: {report['generic_synthesis']['status']}")
    print(f"Generic cells: {generic_stats.get('total_cells')}")
    print(f"Technology mapping: {report['technology_mapping']['status']}")
    print(f"Mapped cells: {mapped_stats.get('mapped_cell_count')}")
    print(f"Pre-layout standard-cell area (um^2): {mapped_stats.get('standard_cell_area_um2')}")
    physical = report["physical_ppa"]
    power = report["power"]
    print(f"Physical PPA: {physical['status']}")
    print(f"Final cell area (um^2): {physical.get('final_stdcell_area_um2')}")
    print(f"Setup WNS (ns): {physical.get('setup_wns_ns')}")
    print(f"Hold WNS (ns): {physical.get('hold_wns_ns')}")
    print(f"Estimated Fmax (MHz): {physical.get('estimated_fmax_mhz')}")
    print(f"Power: {power['status']}")
    print(f"Power (mW): {power.get('power_mw')}")
    print(f"Energy: {report['energy']['status']}")

    if args.physical_artifact is not None:
        return 0 if report["overall_status"].endswith("PHYSICAL_PPA_COMPLETE") else 1

    return (
        0
        if report["overall_status"].startswith(
            ("GENERIC_BASELINE_VALIDATED", "MAPPED_BASELINE_VALIDATED")
        )
        and report["technology_mapping"]["status"] in ("NOT_RUN", "PASS")
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
