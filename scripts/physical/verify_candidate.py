"""Manifest-driven OSS CAD gates for pinned physical verification."""

from __future__ import annotations

import argparse
import json
import math
import tomllib
from pathlib import Path

from agents.candidate_validation import validate_bundle_candidate
from rtlbaseline.backends.base import sha256_file
from rtlbaseline.backends.cdc_physical import CLOCKS, MULTI_CLOCK, validate_identity
from rtlbaseline.backends.orfs_pair import GATES, _relative_candidate, _root_file
from rtlbaseline.backends.physical_profiles import get_profile, validate_sdc
from rtlbaseline.config import load_design
from rtlbaseline.native_pilot import validate_pilot
from rtlbaseline.stages.compile import compile_rtl
from rtlbaseline.stages.equivalence import check_equivalence
from rtlbaseline.stages.simulation import simulate_rtl
from rtlbaseline.stages.synthesis import synthesize_generic
from rtlbaseline.sv_bundle import editable_path, replace_editable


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
    native_provenance = validate_pilot(manifest, pins=pins_path, root=root)
    design = load_design(manifest)
    if (len(design.rtl_files) != 1 and design.bundle is None) or len(design.testbenches) != 1:
        raise ValueError("Physical adapter requires standalone RTL or pinned bundle and one TB")
    with pins_path.open("rb") as stream:
        pins = tomllib.load(stream)
    physical_design = pins["design"]
    golden = editable_path(design)
    if design.bundle is not None:
        profile = get_profile(pins)
        if profile == MULTI_CLOCK:
            if set(design.bundle.clock_ports) != set(CLOCKS):
                raise ValueError("CDC bundle clock ports differ from F09 qualification contract")
        elif len(design.bundle.clock_ports) != 1 or profile != "single_clock":
            raise ValueError("Bundle physical admission requires a supported clock contract")
        pinned_manifest, _ = _repo_path(root, physical_design["bundle_manifest"])
        if pinned_manifest != manifest:
            raise ValueError("Bundle manifest differs from physical pins")
    elif "bundle_manifest" in physical_design:
        raise ValueError("Standalone design cannot declare a bundle manifest")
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
    if design.constraints is not None and sha256_file(design.constraints) != sha256_file(
        constraints
    ):
        raise ValueError("Manifest constraints differ from pinned physical constraints")
    for path in (
        *design.rtl_files,
        *design.testbenches,
        *(p for p, _ in design.testbench_dependencies),
    ):
        _repo_path(root, path)
    if design.bundle is not None:
        for relative, _ in design.bundle.pins:
            _repo_path(root, design.bundle.base / relative)
    if design.bundle is not None and get_profile(pins) != MULTI_CLOCK:
        # Static single-clock admission checks: exact declared clock port must be bound.
        clock = design.bundle.clock_ports[0]
        clocks = [
            line.strip()
            for line in constraints.read_text().splitlines()
            if line.strip().startswith("create_clock ")
        ]
        if len(clocks) != 1 or f"[get_ports {clock}]" not in clocks[0]:
            raise ValueError("Bundle clock port is not explicitly constrained")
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
        **({"native_pilot_provenance": native_provenance} if native_provenance is not None else {}),
        **(
            {
                "bundle_inputs": dict(design.bundle.pins),
                "editable_rtl": design.bundle.editable,
                "clock_ports": list(design.bundle.clock_ports),
            }
            if design.bundle is not None
            else {}
        ),
        **(
            {
                "oracle_dependencies": {
                    str(path.relative_to(root)): digest
                    for path, digest in design.testbench_dependencies
                }
            }
            if design.testbench_dependencies
            else {}
        ),
    }


def verify_candidate(
    *,
    repo_root: str | Path,
    candidate: str | Path,
    output_dir: str | Path,
    testbench_top: str,
    success_marker: str,
    manifest_path: str | Path,
    pins_file: str | Path,
    timeout: float = 300,
) -> dict:
    """Require compilation, self-checking simulation, EQY and synthesis."""
    repo = Path(repo_root).resolve(strict=True)
    contract = validate_design_contract(repo, manifest_path=manifest_path, pins_file=pins_file)
    manifest = _root_file(repo, contract["manifest"])
    validate_pilot(
        manifest,
        testbench_top=testbench_top,
        success_marker=success_marker,
        root=repo,
    )
    reference = load_design(manifest)
    selected, candidate_rel = _relative_candidate(repo, candidate)
    if contract["physical_profile"] == MULTI_CLOCK:
        validate_identity(contract["golden_sha256"], sha256_file(selected))
    validate_bundle_candidate(reference, selected.read_bytes().decode("utf-8"))
    candidate_config = replace_editable(reference, selected)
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
            candidate_files=candidate_config.rtl_files,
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
    parser.add_argument("--manifest", required=True, help="Repo-relative frozen design manifest")
    parser.add_argument("--pins", required=True, help="Repo-relative per-design ORFS TOML")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--testbench-top", required=True)
    parser.add_argument("--success-marker", required=True)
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
