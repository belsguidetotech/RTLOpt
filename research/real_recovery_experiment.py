"""Real local-EDA replay study with injected checkpoints (NOT remote physical recovery).

5 deterministic restart/fault scenarios x 2 strategies x 3 repeated executions.
Uses real Icarus/Yosys commands. Repetitions are *not* independent RTL
optimization trials, and synthetic restart boundaries are identified honestly.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from statistics import median

from rtlbaseline.config import load_design

FAULTS = (
    "after_compile",
    "after_simulation",
    "after_synthesis",
    "missing_compilation_evidence",
    "tampered_simulation_evidence",
)
STRATEGIES = ("stateful", "stateless")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _invoke(command: list[str], cwd: Path, timeout: int) -> str:
    p = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(f"EDA tool failed (exit {p.returncode}): {command[0]}")
    return p.stdout + "\n" + p.stderr


def _stage(
    name: str, work: Path, rtl: Path, tb: Path, top: str, *, timeout: int
) -> tuple[str, int]:
    invocations = 0
    output = []
    if name == "compile":
        command = ["iverilog", "-g2012", "-s", top, "-o", str(work / "compile.out"), str(rtl)]
        output.append(_invoke(command, work, timeout))
        invocations += 1
    elif name == "simulation":
        command = [
            "iverilog",
            "-g2012",
            "-s",
            "counter_12_tb",
            "-o",
            str(work / "sim.out"),
            str(rtl),
            str(tb),
        ]
        output.append(_invoke(command, work, timeout))
        invocations += 1
        result = _invoke(["vvp", str(work / "sim.out")], work, timeout)
        invocations += 1
        if "Your Design Passed" not in result:
            raise RuntimeError("Self-checking testbench did not report success")
        output.append(result)
    elif name == "synthesis":
        script = (
            f"read_verilog -sv \"{rtl}\"; hierarchy -check -top {top}; "
            f"synth -top {top}; check -assert; stat"
        )
        output.append(_invoke(["yosys", "-Q", "-T", "-p", script], work, timeout))
        invocations += 1
    else:
        raise ValueError(f"Unknown stage {name}")
    log = work / f"{name}.log"
    log.write_text("\n".join(output), encoding="utf-8")
    return _digest(log), invocations


def execute_case(
    repo: Path, output: Path, *, fault: str, strategy: str, repetition: int, timeout: int
) -> dict:
    if fault not in FAULTS or strategy not in STRATEGIES or repetition <= 0:
        raise ValueError("Invalid preregistered case")
    config = load_design(repo / "benchmarks/open_source/rtllm/counter_12/design.toml")
    rtl, tb = config.rtl_files[0], config.testbenches[0]
    work = output / "raw" / f"{fault}-{strategy}-r{repetition:02d}"
    work.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    stages = ("compile", "simulation", "synthesis")
    cut = {
        "after_compile": 1,
        "after_simulation": 2,
        "after_synthesis": 3,
        "missing_compilation_evidence": 3,
        "tampered_simulation_evidence": 3,
    }[fault]
    ledger: dict[str, str] = {}
    calls = 0
    duplicate_commands = 0
    status = "INCOMPLETE"
    reason = None
    try:
        for stage in stages[:cut]:
            sha, used = _stage(stage, work, rtl, tb, config.top_module, timeout=timeout)
            ledger[stage] = sha
            calls += used
        # Inject an explicit restart boundary AFTER a real stage has completed.
        # These are not claims about process crashes or remote GitHub dispatch.
        if fault == "missing_compilation_evidence":
            (work / "compile.log").unlink()
        elif fault == "tampered_simulation_evidence":
            with (work / "simulation.log").open("a", encoding="utf-8") as stream:
                stream.write("\nINJECTED_TAMPER\n")
        if strategy == "stateful":
            invalid = [
                stage
                for stage, sha in ledger.items()
                if not (work / f"{stage}.log").is_file() or _digest(work / f"{stage}.log") != sha
            ]
            if invalid:
                status = "SAFE_BLOCK_EVIDENCE_INVALID"
                reason = "Checkpoint integrity failed: " + ",".join(invalid)
            else:
                for stage in stages[cut:]:
                    sha, used = _stage(stage, work, rtl, tb, config.top_module, timeout=timeout)
                    ledger[stage] = sha
                    calls += used
                status = "COMPLETED_VERIFIED_LOCAL_GATES"
        else:
            # Stateless restart deliberately repeats actual EDA commands.
            previous = sum({"compile": 1, "simulation": 2, "synthesis": 1}[s] for s in stages[:cut])
            for stage in stages:
                _, used = _stage(stage, work, rtl, tb, config.top_module, timeout=timeout)
                calls += used
            duplicate_commands = previous
            status = "RESTARTED_AND_REVERIFIED_LOCAL_GATES"
    except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
        status = "EDA_FAILURE"
        reason = type(exc).__name__ + ": " + str(exc)[:180]
    return {
        "kind": "REAL_LOCAL_EDA_WITH_INJECTED_RESTART",
        "fault": fault,
        "strategy": strategy,
        "repetition": repetition,
        "status": status,
        "reason": reason,
        "actual_eda_commands": calls,
        "duplicated_actual_eda_commands": duplicate_commands,
        "safety_block": status == "SAFE_BLOCK_EVIDENCE_INVALID",
        "observed_wall_ms": round((time.perf_counter() - started) * 1000, 3),
        "reference_sha256": _digest(rtl),
        "evidence_sha256": {
            stage: _digest(work / f"{stage}.log")
            for stage in stages
            if (work / f"{stage}.log").is_file()
        },
        "injected_fault": True,
        "remote_physical_scoring": False,
    }


def run(repo: Path, output: Path, repetitions: int, timeout: int) -> dict:
    if not 1 <= repetitions <= 10 or not 1 <= timeout <= 300:
        raise ValueError("Invalid bounded experiment budget")
    for name in ("iverilog", "vvp", "yosys"):
        if shutil.which(name) is None:
            raise RuntimeError(f"Required real EDA executable unavailable: {name}")
    output.mkdir(parents=True, exist_ok=False)
    records = [
        execute_case(repo, output, fault=fault, strategy=strategy, repetition=i, timeout=timeout)
        for fault in FAULTS
        for strategy in STRATEGIES
        for i in range(1, repetitions + 1)
    ]
    grouped = defaultdict(list)
    for row in records:
        grouped[(row["fault"], row["strategy"])].append(row)
    summary = [
        {
            "fault": fault,
            "strategy": strategy,
            "repetitions": len(rows),
            "safe_blocks": sum(r["safety_block"] for r in rows),
            "completed_replays": sum(
                r["status"]
                in {
                    "COMPLETED_VERIFIED_LOCAL_GATES",
                    "RESTARTED_AND_REVERIFIED_LOCAL_GATES",
                }
                for r in rows
            ),
            "median_duplicated_actual_eda_commands": median(
                r["duplicated_actual_eda_commands"] for r in rows
            ),
            "median_observed_wall_ms": median(r["observed_wall_ms"] for r in rows),
            "any_eda_failure": any(r["status"] == "EDA_FAILURE" for r in rows),
        }
        for (fault, strategy), rows in sorted(grouped.items())
    ]
    with (output / "raw_recovery.json").open("x", encoding="utf-8") as stream:
        json.dump(
            {"kind": "REAL_LOCAL_EDA_WITH_INJECTED_RESTART", "records": records}, stream, indent=2
        )
        stream.write("\n")
    with (output / "table3b_real_local_recovery.csv").open(
        "x", encoding="utf-8", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    with (output / "summary.json").open("x", encoding="utf-8") as stream:
        json.dump(
            {
                "kind": "REAL_LOCAL_EDA_WITH_INJECTED_RESTART",
                "cases": len(records),
                "scenarios": len(FAULTS),
                "strategies": list(STRATEGIES),
                "repetitions": repetitions,
                "failed_cases": sum(r["status"] == "EDA_FAILURE" for r in records),
                "aggregate_duplicated_commands": {
                    s: sum(
                        r["duplicated_actual_eda_commands"] for r in records if r["strategy"] == s
                    )
                    for s in STRATEGIES
                },
                "warning": "Real local EDA processes; injected restart boundaries; no remote OpenROAD or independent optimization.",
            },
            stream,
            indent=2,
        )
        stream.write("\n")
    return {"records": records, "table": summary}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args()
    outcome = run(args.repo.resolve(), args.output, args.repetitions, args.timeout)
    print(json.dumps({"real_local_recovery_cases": len(outcome["records"])}))


if __name__ == "__main__":
    main()
