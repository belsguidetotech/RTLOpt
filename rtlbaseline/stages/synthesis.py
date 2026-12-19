"""Generic, technology-independent RTL synthesis using Yosys."""

import json
from collections import Counter
from pathlib import Path

from rtlbaseline.backends.base import get_tool_version, run_tool, sha256_file
from rtlbaseline.config import DesignConfig
from rtlbaseline.sv_bundle import materialize, slang_command


def _yosys_quote(path: Path) -> str:
    """Quote a file path for inclusion in a Yosys command script."""
    value = str(path.resolve())
    if "\n" in value or "\r" in value:
        raise ValueError("Newlines are not permitted in Yosys file paths")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def synthesize_generic(
    config: DesignConfig,
    *,
    log_dir: str | Path,
    timeout: float = 300,
    working_dir: str | Path | None = None,
) -> dict:
    """Synthesize RTL to Yosys generic gates and report cell counts.

    No standard-cell library is used here; the output is NOT physical PPA.
    """
    workdir = (
        Path(working_dir).resolve(strict=True)
        if working_dir is not None
        else config.manifest_path.parent
    )
    output_dir = Path(log_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    script_file = output_dir / "generic_synthesis.ys"
    netlist_file = output_dir / "generic_netlist.json"

    # Never reuse a netlist from a previous successful run.
    netlist_file.unlink(missing_ok=True)

    sources = " ".join(_yosys_quote(path) for path in config.rtl_files)
    bundle_evidence = None
    frontend = f"read_verilog -sv {sources}"
    yosys = ["yosys"]
    if config.bundle is not None:
        workdir, bundle_evidence = materialize(config, output_dir)
        frontend = slang_command(config)
        yosys += ["-m", "slang"]
    script = "\n".join(
        [
            frontend,
            f"prep -top {config.top_module} -flatten"
            if config.bundle
            else f"hierarchy -check -top {config.top_module}",
            f"synth -flatten -top {config.top_module}",
            "check -assert",
            f"write_json {_yosys_quote(netlist_file)}",
            f"stat -top {config.top_module}",
            "",
        ]
    )
    script_file.write_text(script, encoding="utf-8")

    execution = run_tool(
        [*yosys, "-s", str(script_file)],
        cwd=workdir,
        log_dir=output_dir,
        name="generic_synthesis",
        timeout=timeout,
    )

    result = {
        "status": execution.status,
        "tool": "yosys/slang" if config.bundle else "yosys",
        "tool_version": get_tool_version(["yosys", "-V"], cwd=workdir),
        "top_module": config.top_module,
        "technology": None,
        "synthesis_kind": "generic",
        "rtl_files": [
            {"path": str(path), "sha256": sha256_file(path)} for path in config.rtl_files
        ],
        "script_file": str(script_file),
        "script_sha256": sha256_file(script_file),
        "netlist_file": None,
        "netlist_sha256": None,
        "generic_synthesis_stats": None,
        "execution": execution.to_dict(),
        "parse_error": None,
        **({"bundle": bundle_evidence} if config.bundle else {}),
    }

    if execution.status != "PASS":
        return result

    try:
        netlist = json.loads(netlist_file.read_text(encoding="utf-8"))
        cells = netlist["modules"][config.top_module]["cells"]

        if not isinstance(cells, dict):
            raise ValueError("Expected a JSON object for synthesized cells")

        counts = Counter(cell["type"] for cell in cells.values())

    except (OSError, ValueError, TypeError, KeyError) as exc:
        result["status"] = "ERROR"
        result["parse_error"] = f"Netlist validation failed: {exc}"
        return result

    result["netlist_file"] = str(netlist_file)
    result["netlist_sha256"] = sha256_file(netlist_file)
    result["generic_synthesis_stats"] = {
        "total_cells": sum(counts.values()),
        "cells_by_type": dict(sorted(counts.items())),
    }

    return result
