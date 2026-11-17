"""Fail-closed, manifest-driven OSS CAD gates for a physical candidate.

The legacy Counter12 CLI remains valid. New designs MUST supply both a design
manifest and per-design pinned ORFS configuration; the latter must reference
exactly the same single-file golden RTL and top module.
"""

from __future__ import annotations

import argparse
import json
import math
import tomllib
from dataclasses import replace
from pathlib import Path

from rtlbaseline.backends.base import sha256_file
from rtlbaseline.backends.orfs_pair import GATES, _relative_candidate, _root_file
from rtlbaseline.backends.physical_profiles import get_profile, validate_sdc
from rtlbaseline.config import load_design
from rtlbaseline.stages.compile import compile_rtl
from rtlbaseline.stages.equivalence import check_equivalence
from rtlbaseline.stages.simulation import simulate_rtl
from rtlbaseline.stages.synthesis import synthesize_generic

DEFAULT_MANIFEST = "benchmarks/open_source/rtllm/counter_12/design.toml"
DEFAULT_PINS = "configs/toolchains/openroad_orfs.toml"
DESIGN_TESTBENCHES = {
    "counter_12": ("counter_12_tb", "Your Design Passed"),
    "rtlopt_mac": ("rtlopt_mac_tb", "RTLRECIPE_MAC_PASS"),
    "rtlopt_alu64": ("rtlopt_alu64_tb", "RTLRECIPE_ALU64_PASS"),
    "rtlopt_fsm": ("rtlopt_fsm_tb", "RTLRECIPE_FSM_PASS"),
}


def _repo_path(root: Path, supplied: str | Path) -> tuple[Path, str]:
    """Accept an absolute local path only when it is beneath the checkout."""
    name = Path(supplied)
    if name.is_absolute():
        try:
            name = name.relative_to(root)
        except ValueError as exc:
            raise ValueError("Input path is outside the repository") from exc
    path = _root_file(root, str(name))
    return path, str(name)


def validate_design_contract(
    repo_root: str | Path,
    *,
    manifest_path: str | Path,
    pins_file: str | Path,
) -> dict:
    """Check source/top identity before any EDA execution or remote dispatch."""
    root = Path(repo_root).resolve(strict=True)
    manifest, manifest_rel = _repo_path(root, manifest_path)
    pins_path, pins_rel = _repo_path(root, pins_file)
    if pins_path.suffix != ".toml":
        raise ValueError("Physical pins must be TOML")
    design = load_design(manifest)
    if len(design.rtl_files) != 1 or len(design.testbenches) != 1:
        raise ValueError("This physical adapter requires one golden RTL and one self-checking TB")
    with pins_path.open("rb") as stream:
        pins = tomllib.load(stream)
    physical_design = pins["design"]
    golden = design.rtl_files[0]
    rtl_path, rtl_rel = _repo_path(root, physical_design["rtl"])
    if (
        physical_design["id"] != design.design_id
        or physical_design["top_module"] != design.top_module
        or rtl_path != golden
        or sha256_file(golden) != physical_design["rtl_sha256"]
    ):
        raise ValueError("Manifest and physical pins disagree on design, top or golden SHA")
    config, _ = _repo_path(root, physical_design["config"])
    constraints, _ = _repo_path(root, physical_design["constraints"])
    # load_design resolves symlinks; check the recorded paths as well so a
    # manifest cannot introduce oracle inputs outside the checkout.
    for path in (*design.rtl_files, *design.testbenches):
        _repo_path(root, path)
    period = pins["physical"]["clock_period_ns"]
    if type(period) not in (int, float) or not math.isfinite(period) or period <= 0:
        raise ValueError("Physical clock period must be positive")
    validate_sdc(
        get_profile(pins), constraints, period, legacy_untyped="profile" not in pins["physical"]
    )
    return {
        "manifest": manifest_rel,
        "manifest_sha256": sha256_file(manifest),
        "pins": pins_rel,
        "pins_sha256": sha256_file(pins_path),
        "design_id": design.design_id,
        "top_module": design.top_module,
        "golden_path": rtl_rel,
        "golden_sha256": sha256_file(golden),
        "testbench_sha256": sha256_file(design.testbenches[0]),
        "config_sha256": sha256_file(config),
        "sdc_sha256": sha256_file(constraints),
        "physical_profile": get_profile(pins),
    }


def verify_candidate(
    *,
    repo_root: str | Path,
    candidate: str | Path,
    output_dir: str | Path,
    testbench_top: str,
    success_marker: str,
    timeout: float = 300,
    manifest_path: str | Path | None = None,
    pins_file: str | Path | None = None,
) -> dict:
    """Require compile, self-checking simulation, EQY and Yosys synthesis to PASS."""
    repo = Path(repo_root).resolve(strict=True)
    if (manifest_path is None) != (pins_file is None):
        raise ValueError("Supply BOTH --manifest and --pins for a non-legacy design")
    legacy = manifest_path is None
    if legacy:
        # Preserve the historical Counter12 behavior exactly. New designs
        # must use both explicit inputs and the stricter hash-bound contract.
        manifest = _root_file(repo, DEFAULT_MANIFEST)
        reference = load_design(manifest)
        if reference.top_module != "verified_counter_12" or len(reference.rtl_files) != 1:
            raise ValueError("Unexpected legacy Counter12 manifest")
        contract = {
            "manifest": DEFAULT_MANIFEST,
            "manifest_sha256": sha256_file(manifest),
            "pins": DEFAULT_PINS,
            "pins_sha256": None,
            "golden_sha256": sha256_file(reference.rtl_files[0]),
            "testbench_sha256": (
                sha256_file(reference.testbenches[0]) if len(reference.testbenches) == 1 else None
            ),
        }
    else:
        contract = validate_design_contract(repo, manifest_path=manifest_path, pins_file=pins_file)
        manifest = _root_file(repo, contract["manifest"])
        reference = load_design(manifest)
        expected = DESIGN_TESTBENCHES.get(reference.design_id)
        if expected is not None and (testbench_top, success_marker) != expected:
            raise ValueError("Testbench top and success marker differ from frozen design contract")
    selected, candidate_rel = _relative_candidate(repo, candidate)
    candidate_config = replace(reference, rtl_files=(selected,))
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=False)
    raw: dict = {}
    raw["compilation"] = compile_rtl(
        candidate_config, log_dir=output / "compilation", timeout=timeout
    )
    if raw["compilation"]["status"] == "PASS":
        raw["functional_simulation"] = simulate_rtl(
            candidate_config,
            testbench_top=testbench_top,
            success_marker=success_marker,
            log_dir=output / "simulation",
            timeout=timeout,
        )
    if raw.get("functional_simulation", {}).get("status") == "PASS":
        raw["formal_equivalence"] = check_equivalence(
            reference,
            candidate_files=(selected,),
            log_dir=output / "formal",
            timeout=timeout,
        )
    if raw.get("formal_equivalence", {}).get("status") == "PASS":
        raw["generic_synthesis"] = synthesize_generic(
            candidate_config, log_dir=output / "synthesis", timeout=timeout
        )
    stages = {gate: {"status": raw.get(gate, {}).get("status", "NOT_RUN")} for gate in GATES}
    status = "PASS" if all(stage["status"] == "PASS" for stage in stages.values()) else "FAIL"
    record = {
        "schema_version": "1.1",
        "status": status,
        "design_id": reference.design_id,
        "top_module": reference.top_module,
        "manifest_path": contract["manifest"],
        "manifest_sha256": contract["manifest_sha256"],
        "pins_file": contract["pins"],
        "pins_sha256": contract["pins_sha256"],
        "candidate_path": candidate_rel,
        "candidate_sha256": sha256_file(selected),
        "golden_sha256": contract["golden_sha256"],
        "testbench_sha256": contract["testbench_sha256"],
        "testbench_top": testbench_top,
        "success_marker": success_marker,
        "stages": stages,
        "raw_stages": raw,
        "design_contract": contract,
    }
    with (output / "verification.json").open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--manifest", help="Repo-relative frozen design manifest")
    parser.add_argument("--pins", help="Repo-relative per-design ORFS TOML")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--testbench-top", default="counter_12_tb")
    parser.add_argument("--success-marker", default="Your Design Passed")
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    record = verify_candidate(
        repo_root=args.repo,
        manifest_path=args.manifest,
        pins_file=args.pins,
        candidate=args.candidate,
        output_dir=args.output_dir,
        testbench_top=args.testbench_top,
        success_marker=args.success_marker,
        timeout=args.timeout,
    )
    print(json.dumps({"status": record["status"], "stages": record["stages"]}))
    return 0 if record["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
