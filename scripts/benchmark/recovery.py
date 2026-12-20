"""Reproduce twelve blocked scenarios and test explicitly labeled repair proposals.

Diagnostics and proposed variants never qualify an identity, change a lock,
dispatch a physical job, or generate an optimization score.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
from dataclasses import replace
from pathlib import Path

IDENTITY = {
    "div_16bit": (50553535522, "FORMAL_TIMEOUT"),
    "secworks_aes": (50556692980, "FORMAL_TIMEOUT"),
    "secworks_sha256": (50556692994, "FORMAL_ERROR"),
    "alu": (50643255705, "FORMAL_ERROR"),
    "multi_booth_8bit": (50643344177, "PHYSICAL_UNMAPPED_ASYNC_LOAD"),
}
NATIVE = (
    "ring_counter",
    "clkgenerator",
    "freq_divbyeven",
    "float_multi",
    "radix2_div",
    "synchronizer",
    "secworks_uart",
)
# Exactly one source change per proposal. The source lock is never changed.
PROPOSALS = {
    "synchronizer": {
        "kind": "RTL_SPEC_REPAIR_PROPOSAL",
        "file": "verified_synchronizer.v",
        "old": "if(!brstn)\ten_data_reg <= 0;",
        "new": "if(!arstn)\ten_data_reg <= 0;",
        "reason": "Source-domain reset predicate must match its arstn sensitivity and spec.",
    },
    "freq_divbyeven": {
        "kind": "ORACLE_SYNTAX_REPAIR_PROPOSAL",
        "file": "testbench.v",
        "old": ") checker (",
        "new": ") checker_inst (",
        "reason": "checker is a SystemVerilog keyword; rename only the instance, not the oracle.",
    },
}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def patch_exact(data: bytes, old: bytes, new: bytes) -> bytes:
    """Reject a changed or ambiguous expected input; never guess a patch location."""
    if not old or old == new or data.count(old) != 1:
        raise ValueError("Expected exactly one occurrence of the reviewed repair pattern")
    return data.replace(old, new, 1)


def select_rows(rows, group="all", designs=()):
    index = {row["design"]: row for row in rows}
    if len(index) != len(rows):
        raise ValueError("Duplicate registry design")
    if group not in {"all", "identity", "native"}:
        raise ValueError("Unknown recovery group")
    names = (
        tuple(IDENTITY) + NATIVE
        if group == "all"
        else tuple(IDENTITY)
        if group == "identity"
        else NATIVE
    )
    if designs:
        if len(set(designs)) != len(designs) or set(designs) - set(names):
            raise ValueError("Select distinct designs in the requested recovery group")
        names = tuple(designs)
    result = []
    for name in names:
        row = index[name]
        expected = "READY_IDENTITY_ATTEMPT" if name in IDENTITY else "NATIVE_FAILED"
        if row["admission"] != expected:
            raise ValueError(f"Registry admission changed for {name}; review recovery list")
        result.append(row)
    return result


def plan_row(row):
    name = row["design"]
    previous = IDENTITY.get(name)
    return {
        "design": name,
        "design_id": row["id"],
        "level": row["level"],
        "group": "identity" if previous else "native",
        "frozen_native_stages": row["native_stages"],
        "historical_hosted_run": previous[0] if previous else None,
        "historical_blocker": previous[1] if previous else "NATIVE_CHECK_FAILED",
        "probe_available": name in PROPOSALS,
        "admission": False,
    }


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")


def collect_log(stage, execution):
    if not isinstance(execution, dict) or not execution.get("log_file"):
        return None
    path = Path(execution["log_file"])
    if not path.is_file() or path.is_symlink():
        return {"stage": stage, "status": "MISSING_LOG"}
    data = path.read_bytes()
    return {
        "stage": stage,
        "path": str(path),
        "sha256": digest(data),
        "tail": data.decode(errors="replace").splitlines()[-45:],
    }


def run_native(config, row, output, timeout):
    """Independent native checks, not a reference admission or a formal proof."""
    from rtlbaseline.native_expansion import native_case_count_ok
    from rtlbaseline.stages.compile import compile_rtl
    from rtlbaseline.stages.simulation import simulate_rtl
    from rtlbaseline.stages.synthesis import synthesize_generic

    output.mkdir(parents=True, exist_ok=False)
    stages = {}
    for label, call in (
        ("compilation", compile_rtl),
        ("functional_simulation", simulate_rtl),
        ("generic_synthesis", synthesize_generic),
    ):
        kwargs = {"log_dir": output, "timeout": timeout, "working_dir": output}
        if label == "functional_simulation":
            kwargs.update(
                testbench_top=row["testbench_top"],
                success_marker=row["success_marker"],
                failure_markers=tuple(row["failure_markers"]),
            )
        try:
            stages[label] = call(config, **kwargs)
        except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
            stages[label] = {"status": "ERROR", "reason": str(exc)}
    simulation = stages["functional_simulation"]
    count = row.get("expected_native_case_count")
    if count is not None and simulation["status"] == "PASS":
        execution = simulation.get("execution") or {}
        path = Path(execution.get("log_file") or output / "missing.log")
        success = path.is_file() and native_case_count_ok(
            path.read_text(errors="replace"), count
        )
        simulation["diagnostic_native_case_count_valid"] = success
        if not success:
            simulation.update(status="FAIL", reason="Expected original case count absent")
    logs = []
    for name, stage in stages.items():
        for key in ("compilation", "execution"):
            log = collect_log(f"{name}.{key}", stage.get(key))
            if log:
                logs.append(log)
    compact = {name: stage.get("status", "ERROR") for name, stage in stages.items()}
    receipt = {
        "status": (
            "NATIVE_DIAGNOSTIC_PASS"
            if all(v == "PASS" for v in compact.values())
            else "NATIVE_DIAGNOSTIC_FAILED"
        ),
        "stages": compact,
        "raw_stages": stages,
        "logs": logs,
        "admission": False,
        "physical_status": "NOT_MEASURED",
    }
    write_json(output / "diagnostic.json", receipt)
    return receipt


def probe_proposal(repo, row, config, dest, timeout):
    spec = PROPOSALS[row["design"]]
    original = repo / row["base"] / spec["file"]
    original_bytes = original.read_bytes()
    changed = patch_exact(original_bytes, spec["old"].encode(), spec["new"].encode())
    dest.mkdir(exist_ok=False)
    variant = dest / spec["file"]
    variant.write_bytes(changed)
    if spec["kind"] == "RTL_SPEC_REPAIR_PROPOSAL":
        if original not in config.rtl_files:
            raise ValueError("Reviewed RTL is not in native manifest")
        adjusted = replace(
            config,
            rtl_files=tuple(variant if path == original else path for path in config.rtl_files),
        )
    else:
        if config.testbenches != (original,) or config.testbench_dependencies:
            raise ValueError("Expected standalone original testbench")
        adjusted = replace(config, testbenches=(variant,))
    provenance = {
        "kind": spec["kind"],
        "reason": spec["reason"],
        "original_path": str(original),
        "original_sha256": digest(original_bytes),
        "variant_path": str(variant),
        "variant_sha256": digest(changed),
        "admission": False,
        "requires_review": True,
    }
    write_json(dest / "proposal.json", provenance)
    return {
        **provenance,
        "diagnostic": run_native(adjusted, row, dest / "checks", timeout),
    }


def main():
    from agents.toolchain_preflight import run_preflight, save_snapshot
    from rtlbaseline.config import load_design
    from rtlbaseline.native_expansion import read_expansion, validate_row
    from scripts.benchmark.review_blocked import verify_identity_row

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    p.add_argument("--group", choices=("all", "identity", "native"), default="all")
    p.add_argument("--design", action="append", default=[])
    p.add_argument("--plan", action="store_true", help="Print the frozen recovery list only")
    p.add_argument("--out", type=Path)
    p.add_argument(
        "--toolchain-config",
        type=Path,
        default=Path("configs/toolchains/oss_cad_suite.toml"),
    )
    p.add_argument("--timeout", type=float, default=300)
    p.add_argument("--probe-proposals", action="store_true")
    args = p.parse_args()
    repo = args.repo.resolve(strict=True)
    rows = select_rows(read_expansion(repo)["designs"], args.group, args.design)
    for row in rows:
        validate_row(repo, row)
    if args.plan:
        print(json.dumps([plan_row(row) for row in rows], indent=2))
        return 0
    if args.out is None or not math.isfinite(args.timeout) or args.timeout <= 0:
        p.error("Execution requires --out and a finite positive timeout")
    out = args.out.resolve()
    if out.is_relative_to(repo) and not out.is_relative_to(repo / "experiments"):
        p.error("Use a fresh output outside the repository or under experiments/")
    if out.exists():
        p.error("Recovery output directory already exists; use a fresh path")
    toolchain = args.toolchain_config
    if not toolchain.is_absolute():
        toolchain = repo / toolchain
    snapshot = run_preflight(toolchain)
    out.mkdir(parents=True, exist_ok=False)
    save_snapshot(snapshot, out / "toolchain.json")
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=repo, text=True, timeout=15
    ).strip()
    write_json(
        out / "context.json",
        {"runtime_revision": commit, "plan": [plan_row(row) for row in rows]},
    )
    results = []
    for row in rows:
        name = row["design"]
        dest = out / name
        dest.mkdir(exist_ok=False)
        entry = {**plan_row(row), "physical_status": "NOT_MEASURED"}
        try:
            if name in IDENTITY:
                diagnostic = verify_identity_row(repo, row, dest, args.timeout)
            else:
                config = load_design(repo / row["base"] / row["native_manifest"])
                diagnostic = run_native(config, row, dest / "original", args.timeout)
            entry["diagnostic"] = diagnostic
            if args.probe_proposals and name in PROPOSALS:
                entry["proposal"] = probe_proposal(
                    repo, row, config, dest / "proposal", args.timeout
                )
        except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
            entry["diagnostic_error"] = str(exc)
        # Recheck frozen files even if the tool or proposal encountered an error.
        validate_row(repo, row)
        write_json(dest / "review.json", entry)
        results.append(entry)
        print(
            json.dumps(
                {
                    "design": name,
                    "diagnostic_status": entry.get("diagnostic", {}).get(
                        "verification_status", entry.get("diagnostic", {}).get("status", "ERROR")
                    ),
                    "admission": False,
                    "report": str(dest / "review.json"),
                }
            ),
            flush=True,
        )
    write_json(out / "summary.json", results)
    return 0 if all("diagnostic" in item and "diagnostic_error" not in item for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
