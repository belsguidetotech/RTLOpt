#!/usr/bin/env python3
"""Reproducible, conservative Cadence baseline runner for Cadence APB example.
Write only metadata and tool-generated results to output directory. Requires Python 3.6+
Examples used:
    python3 eshop_cadence_baseline.py inspect --out ~/rtloopt_cadence_apb
    python3 eshop_cadence_baseline.py simulate --out ~/rtloopt_cadence_apb
    python3 eshop_cadence_baseline.py prepare-genus \
        --out ~/rtloopt_cadence_apb \
        --sources ~/synth_sources.txt --liberty /AUTHORIZED/PATH/standard.lib \
        --sdc ~/apb_constraints.sdc
    python3 eshop_cadence_baseline.py genus --out ~/rtloopt_cadence_apb \
        --script ~/rtloopt_cadence_apb/prepared/genus.tcl
    python3 eshop_cadence_baseline.py report --out ~/rtloopt_cadence_apb
Important:
* Inspect apb_subsystem.irunargs before preparing synth_sources.txt; run_lp.f includes
UVM/testbench sources.
* Innovus needs an independently validated flow (netlist + LEF + MMMC).
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_EXAMPLE = Path("/opt/cds/XCELIUMMAIN2209/doc/LowPower1801/examples/apb_subsystem")

TOOL_PATHS = {
    "xcelium": (
        "/opt/cds/XCELIUMMAIN2209/tools.lnx86/bin/xrun",
        "/opt/cds/XCELIUMMAIN2209/bin/xrun",
    ),
    "genus": ("/opt/cds/GENUS21/tools.lnx86/bin/genus",),
    "innovus": ("/opt/cds/INNOVUS2118/tools.lnx86/bin/innovus",),
}

RTL_REL = {
    "dut": "designs/socv/rtl/rtl_lpw/apb_subsystem/rtl/apb_subsystem_0.v",
    "gpio_veneer": "designs/socv/rtl/rtl_lpw/apb_subsystem/rtl/gpio_veneer.v",
    "gpio_lite": "designs/socv/rtl/rtl_lpw/gpio/rtl/gpio_lite.v",
    "gpio_lite_subunit": "designs/socv/rtl/rtl_lpw/gpio/rtl/gpio_lite_subunit.v",
    "simulation_top": (
        "soc_verification_lib/sv_cb_ex_lib/apb_subsystem/tb/sv/apb_subsystem_top.sv"
    ),
    "synthesis_filelist": ("designs/socv/rtl/rtl_lpw/apb_subsystem/rtl/apb_subsystem.irunargs"),
}


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_json_new(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as dst:
        json.dump(document, dst, indent=2, sort_keys=True)
        dst.write("\n")


def tool_binary(name):
    for candidate in TOOL_PATHS[name]:
        path = Path(candidate)
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return shutil.which({"xcelium": "xrun", "genus": "genus", "innovus": "innovus"}[name])


def design_paths(example):
    rak = example / "RAK_SOURCE_CODE"
    return rak, {name: rak / rel for name, rel in RTL_REL.items()}


def inventory(example):
    rak, paths = design_paths(example)
    additional = {
        "xcelium_run_filelist": example / "run_lp.f",
        "low_power_upf": example / "1801/apb_subsystem.upf",
        "testbench_upf": example / "1801/testbench.upf",
    }
    files = {}
    for name, path in dict(paths, **additional).items():
        record = {"path": str(path), "exists": path.is_file()}
        if path.is_file() and os.access(path, os.R_OK):
            record["sha256"] = digest(path)
        files[name] = record
    return {
        "date_utc": utc_now(),
        "dataset": "Cadence Xcelium APB subsystem example",
        "example_root": str(example),
        "rak_source_code": str(rak),
        "dut_top": "apb_subsystem_0",
        "testbench_top": "apb_subsystem_top",
        "files": files,
        "binaries": {k: tool_binary(k) for k in TOOL_PATHS},
        "technology_library": "not_selected",
        "physical_pdk": "not_selected",
        "notes": [
            "The Xcelium run_lp.f filelist mixes RTL, UVM and testbench files.",
            "Select a separate ordered synthesizable RTL list for Genus.",
            "Do not assume access to /opt/TSMCPDK*; validate authorized libraries.",
            "Tool presence does not establish that a license is available.",
        ],
    }


def run_stage(name, command, out, environment, timeout, source_files):
    stage_dir = out / "runs" / name
    stage_json = out / "stages" / (name + ".json")
    if stage_json.exists() or stage_dir.exists():
        raise FileExistsError(
            "Existing stage evidence detected: {} or {}. Use a new --out directory "
            "to preserve the previous run.".format(stage_dir, stage_json)
        )
    stage_dir.mkdir(parents=True, exist_ok=False)
    log_file = stage_dir / "console.log"
    start = time.monotonic()
    timed_out = False
    try:
        with log_file.open("x", encoding="utf-8") as log:
            result = subprocess.run(
                command,
                cwd=str(stage_dir),
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=False,
                universal_newlines=True,
            )
        code = result.returncode
    except subprocess.TimeoutExpired:
        code = None
    elapsed = round(time.monotonic() - start, 2)
    log_text = log_file.read_text(encoding="utf-8", errors="replace")
    summaries = {}
    for severity, count in re.findall(r"(?m)^\s*UVM_(ERROR|FATAL)\s*:\s*(\d+)\b", log_text):
        summaries[severity] = int(count)
    severe = bool(
        re.search(r"\*E, |UVM_(ERROR|FATAL)\s*[@(]", log_text)
        or any(count > 0 for count in summaries.values())
    )
    status = "timeout" if timed_out else "failed" if code != 0 or severe else "tool_completed"
    record = {
        "stage": name,
        "date_utc": utc_now(),
        "status": status,
        "exit_code": code,
        "timed_out": timed_out,
        "wall_seconds": elapsed,
        "command": command,
        "working_directory": str(stage_dir),
        "log": str(log_file),
        "severe_log_pattern_present": severe,
        "uvm_error_and_fatal_summary": summaries,
        "inputs": {str(p): digest(p) for p in source_files if p.is_file()},
        "note": (
            "Tool completion is not functional equivalence or validated PPA; "
            "inspect the native reports and testbench summary."
        ),
    }
    write_json_new(stage_json, record)
    print(json.dumps(record, indent=2))
    if status != "tool_completed":
        sys.exit(1)


def require_file(path, label):
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError("{} not found: {}".format(label, path))
    return path


def tcl_literal(value):
    """Quote a string used as Tcl literal, without evaluating substitutions."""
    s = str(value)
    if any(ch in s for ch in "{}\\\n\r"):
        raise ValueError("Tcl path contains unsupported special character: {!r}".format(s))
    return "{" + s + "}"


def synth_filelist(path, example):
    """A deliberately simple list: one RTL path per line, no compiler flags."""
    result = []
    example = example.resolve()
    for lineno, original in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        item = original.strip()
        if not item or item.startswith("#"):
            continue
        if item.startswith("-") or item.startswith("+") or " " in item:
            raise ValueError("{}:{} not a plain RTL pathname".format(path, lineno))
        p = Path(os.path.expandvars(item)).expanduser()
        if not p.is_absolute():
            p = path.parent / p
        p = require_file(p, "RTL source")
        if os.path.commonpath([str(example), str(p)]) != str(example):
            raise ValueError("Source outside Cadence example root: {}".format(p))
        if p.suffix.lower() not in (".v", ".sv"):
            raise ValueError("Only synthesizable .v/.sv source entries allowed: {}".format(p))
        if "/tb/" in str(p) or "/soc_verification_lib/" in str(p):
            raise ValueError("Testbench/verification file in synthesis list: {}".format(p))
        result.append(p)
    if not result:
        raise ValueError("Synthesizable RTL list is empty")
    if not any(p.name == "apb_subsystem_0.v" for p in result):
        raise ValueError("Expected DUT source apb_subsystem_0.v is missing")
    return result


def prepare_genus(args, out, example):
    sources_path = require_file(args.sources, "Ordered RTL filelist")
    sources = synth_filelist(sources_path, example)
    liberty = [require_file(x, "Authorized Liberty library") for x in args.liberty]
    sdc = require_file(args.sdc, "SDC timing constraints") if args.sdc else None
    target = out / "prepared" / "genus.tcl"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError("Would overwrite prepared Tcl: {}".format(target))
    lines = [
        "# DRAFT: REVIEW before execution (defines, parameters, include paths, SDC).",
        "# Generated without modifying Cadence or PDK installations.",
        "set_db library [list {}]".format(" ".join(map(tcl_literal, liberty))),
    ]
    for source in sources:
        lines.append("read_hdl -sv {}".format(tcl_literal(source)))
    lines.extend(["elaborate apb_subsystem_0", "check_design"])
    if sdc:
        lines.append("read_sdc {}".format(tcl_literal(sdc)))
    lines.extend(
        [
            "syn_generic",
            "syn_map",
            "syn_opt",
            "report_area > genus_area.rpt",
            "report_timing > genus_timing.rpt",
            "write_hdl > genus_mapped.v",
            "# Confirm mapped library, unresolved cells, constraints, timing coverage.",
            "exit",
        ]
    )
    with target.open("x", encoding="utf-8") as dst:
        dst.write("\n".join(lines) + "\n")
    manifest = {
        "date_utc": utc_now(),
        "script": str(target),
        "script_sha256": digest(target),
        "ordered_source_count": len(sources),
        "ordered_sources": [{"path": str(p), "sha256": digest(p)} for p in sources],
        "liberty_paths": [str(p) for p in liberty],
        "sdc": str(sdc) if sdc else None,
        "status": "draft_requires_review",
    }
    write_json_new(out / "prepared" / "genus_manifest.json", manifest)
    print(json.dumps(manifest, indent=2))


def build_report(out, example):
    stages = {}
    for name in ("xcelium", "genus", "innovus"):
        path = out / "stages" / (name + ".json")
        stages[name] = (
            json.loads(path.read_text(encoding="utf-8"))
            if path.is_file()
            else {"status": "not_run"}
        )
    preflight = out / "inventory.json"
    result = {
        "schema_version": "eshop.cadence.baseline.v1",
        "date_utc": utc_now(),
        "benchmark_id": "cadence_apb_subsystem_0",
        "benchmark_classification": "Cadence-installed example, not verified proprietary IP",
        "reference_rtl": str(design_paths(example)[1]["dut"]),
        "dut_top": "apb_subsystem_0",
        "simulation_top": "apb_subsystem_top",
        "source_inventory": str(preflight) if preflight.is_file() else None,
        "stages": stages,
        "functional_validation": {
            "status": "requires_testbench_result_review",
            "formal_equivalence": "not_run",
        },
        "metrics": {
            "mapped_cell_area_um2": None,
            "critical_path_ns": None,
            "setup_slack_ns": None,
            "total_power_mw": None,
            "energy_pj": None,
            "routed_wirelength_um": None,
        },
        "ppa_status": "unmeasured_until_reports_and_library_are_verified",
        "notice": (
            "Null values are intentional. Extract numeric PPA only from reviewed "
            "technology-mapped/place-and-route reports with named units and corners."
        ),
    }
    write_json_new(out / "baseline_report.json", result)
    print(json.dumps(result, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "command", choices=("inspect", "simulate", "prepare-genus", "genus", "innovus", "report")
    )
    parser.add_argument("--example-root", type=Path, default=DEFAULT_EXAMPLE)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=3600, help="Tool stage timeout, seconds")
    parser.add_argument(
        "--sources", type=Path, help="Ordered list of synthesizable RTL paths, one per line"
    )
    parser.add_argument(
        "--liberty", type=Path, action="append", default=[], help="Authorized Liberty (repeatable)"
    )
    parser.add_argument("--sdc", type=Path, help="Timing constraints; needed for timing baseline")
    parser.add_argument("--script", type=Path, help="Reviewed Genus/Innovus Tcl script")
    args = parser.parse_args(argv)
    example = args.example_root.expanduser().resolve()
    out = args.out.expanduser().resolve()
    if not example.is_dir():
        parser.error("Cadence example not found: {}".format(example))
    if args.timeout < 1:
        parser.error("--timeout must be positive")

    if args.command == "inspect":
        info = inventory(example)
        write_json_new(out / "inventory.json", info)
        print(json.dumps(info, indent=2))
    elif args.command == "simulate":
        binary = tool_binary("xcelium")
        if not binary:
            parser.error("xrun executable not found; check Xcelium installation")
        filelist = require_file(example / "run_lp.f", "Xcelium filelist")
        env = os.environ.copy()
        env["RAK_SOURCE_CODE"] = str(example / "RAK_SOURCE_CODE")
        # xrun without -R compiles/elaborates/runs in one invocation. -R alone
        # presumes that the simulation snapshot already exists.
        cmd = [binary, "-64bit", "-uvm", "-f", str(filelist), "-top", "apb_subsystem_top"]
        run_stage("xcelium", cmd, out, env, args.timeout, [filelist])
    elif args.command == "prepare-genus":
        if not args.sources or not args.liberty:
            parser.error("prepare-genus requires --sources and at least one --liberty")
        prepare_genus(args, out, example)
    elif args.command in ("genus", "innovus"):
        if not args.script:
            parser.error("{} requires a reviewed --script Tcl file".format(args.command))
        tool = tool_binary(args.command)
        if not tool:
            parser.error("{} executable not found".format(args.command))
        tcl = require_file(args.script, "Reviewed Tcl")
        # Both tools accept '-files' in batch use. The Tcl controls all PDK paths.
        cmd = [tool, "-no_gui", "-files", str(tcl)]
        if args.command == "genus":
            cmd[1:1] = ["-batch", "-abort_on_error"]
        run_stage(args.command, cmd, out, os.environ.copy(), args.timeout, [tcl])
    else:
        build_report(out, example)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        print("ERROR: {}".format(exc), file=sys.stderr)
        sys.exit(2)
