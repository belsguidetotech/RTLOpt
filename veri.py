"""Deterministic RTL baseline smoke-test pipeline."""

import hashlib
import json
import time
import re
import subprocess

from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

# proj path
ROOT = Path(__file__).resolve().parent
RTL_FILE = ROOT / "baseline.v"
REPORT_DIR = ROOT / "reports"
REPORT_DIR.mkdir(exist_ok=True)

NETLIST_FILE = REPORT_DIR / "generic_netlist.json"

# detect module name

rtl_code = RTL_FILE.read_text(encoding="utf-8")

modules = re.findall(
    r"(?m)^\s*module\s+([a-zA-Z_][a-zA-Z0-9_$]*)\b",
    rtl_code,
)

if len(modules) != 1:
    raise ValueError(
        f"Expected one module, found: {modules}. "
        "Specify the top module explicitly for multi-module designs."
    )

top_module = modules[0]
print("Detected module:", top_module)

# exec EDA tools and save logs

def run_tool(command, log_name, timeout=120):
    start = time.perf_counter()
    try: 
        result = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

        status = "PASS" if result.returncode == 0 else "FAIL"
        returncode = result.returncode
        stdout = result.stdout
        stderr = result.stderr

    except (FileNotFoundError, subprocess.TimeoutExpired) as error:
        status = "ERROR"
        returncode = None
        stdout = ""
        stderr = str(error)

    duration = round(time.perf_counter() - start, 2)

    log = (
        f"Command: {' '.join(map(str, command))}\n"
        f"Status: {status}\n"
        f"Return code: {returncode}\n"
        f"Duration: {duration} seconds\n"
        f"\n--- STDOUT ---\n{stdout}"
        f"\n--- STDERR ---\n{stderr}"
    )

    log_path = REPORT_DIR / log_name
    log_path.write_text(log, encoding="utf-8")

    return {
        "status": status,
        "returncode": returncode,
        "duration_seconds": duration,
        "log": str(log_path.relative_to(ROOT)),
    }


# initialize baseline report
report = {
    "design": RTL_FILE.name,
    "top_module": top_module,
    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    "rtl_sha256": hashlib.sha256(RTL_FILE.read_bytes()).hexdigest(),
    "compilation": None,
    "synthesis": None,
    "generic_synthesis_status": None,
    "functional_simulation": "NOT_RUN",
    "ppa": {
        "area_um2": None,
        "delay_ns": None,
        "power_mw": None,
        "energy_pj_per_operation": None,
    },
}

# compile 
report["compilation"] = run_tool(
    [
        "iverilog",
        "-g2012",
        "-Wall",
        "-s", top_module,
        "-t", "null",
        RTL_FILE.name,
    ],
    "compile.log",
)
print("Compilation:", report["compilation"]["status"])

# synthesize
if report["compilation"]["status"] == "PASS":
    NETLIST_FILE.unlink(missing_ok=True)
    script = (
        f"read_verilog -sv {RTL_FILE.name}\n"
        f"hierarchy -check -top {top_module}\n"
        f"synth -flatten -top {top_module}\n"
        "check -assert\n"
        "write_json reports/generic_netlist.json\n"
        "stat\n"
    )
    script_file = REPORT_DIR / "synth.ys"
    script_file.write_text(script, encoding="utf-8")
    report["synthesis"] = run_tool(
        ["yosys", "-s", "reports/synth.ys"],
        "synthesis.log",
        timeout=300,
    )
    print("Synthesis:", report["synthesis"]["status"])

# extract statistics of generic gate
if (
    report["synthesis"]["status"] == "PASS"
    and NETLIST_FILE.exists()
):
    netlist = json.loads(
        NETLIST_FILE.read_text(encoding="utf-8")
    )
    cells = netlist["modules"][top_module]["cells"]
    cell_types = Counter(
        cell["type"] for cell in cells.values()
    )
    report["generic_synthesis_stats"] = {
        "total_cells": len(cells),
        "cells_by_type": dict(sorted(cell_types.items())),
        "netlist_file": "reports/generic_netlist.json",
    }
else:
    report["synthesis"] = {"status": "SKIPPED"}

# save baseline
report_file = REPORT_DIR / "baseline_report.json"
report_file.write_text(
    json.dumps(report, indent=2),
    encoding="utf-8",
)
print("\nReport saved to:", report_file)

# iverilog: verilog simulation and synthesis tool used to compile verilog code, run testbenches, and simulate circuit behavior
# yosys: open-source rtl synthesis framework that takes behavioral verilog code and transform it into logical gate-level netlist
