"""Automatic *local* ORFS trigger for existing formally verified RTLRecipe attempts.

This is a CPU-only, fail-closed physical measurement sidecar. It does NOT
silently attach GitHub-shaped physical evidence or change historical selections.
The native and Docker backends require the exact pinned ORFS checkout and
technology libraries; no tools are downloaded without --execute.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Physical tool modules are imported only for doctor/execute. Candidate discovery
# remains usable on a login node or laptop without the EDA Python environment.

REPO = Path(__file__).resolve().parents[2]
GATES = ("compilation", "functional_simulation", "generic_synthesis")
CANDIDATE_ID = re.compile(r"[a-zA-Z0-9_-]{4,90}\Z")


@dataclass(frozen=True)
class Eligible:
    design_key: str
    candidate_id: str
    trial: Path
    candidate: Path
    evaluation: Path
    evaluation_sha256: str
    manifest: Path
    pins: Path
    testbench_top: str
    success_marker: str


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _under_repo(path: Path) -> Path:
    if path.is_symlink():
        raise ValueError(f"Symlink input rejected: {path}")
    path = path.resolve(strict=True)
    if not path.is_file() or not path.is_relative_to(REPO.resolve()):
        raise ValueError(f"Unsafe repository input: {path}")
    return path


def _read_settings(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or "designs" not in obj:
        raise ValueError("Invalid design configuration")
    return obj


def _config_map(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Design-adaptive physical admission; no benchmark names in code."""
    result = {}
    for item in plan["designs"]:
        pins = item.get("physical_pins")
        if not pins:
            continue  # Physical configuration not yet admitted for this design.
        if item["id"] in result:
            raise ValueError(f"Duplicate physical design: {item['id']}")
        result[item["id"]] = item
    return result


def scan(results_root: Path, plan: dict[str, Any]) -> list[Eligible]:
    """Inspect *all* verified attempts, not just generic-cell winners."""
    designs = _config_map(plan)
    found = []
    seen: set[tuple[str, str]] = set()
    root = results_root.resolve(strict=True)
    for path in sorted((root / "trials").glob("*/*/*/*/evaluations/*/evaluation.json")):
        design_key = path.relative_to(root / "trials").parts[0]
        if design_key not in designs:
            continue
        attempt = path.parents[2]
        if not CANDIDATE_ID.fullmatch(attempt.name):
            continue
        result = json.loads(path.read_text(encoding="utf-8"))
        if result.get("overall_status") not in {"VERIFIED", "ELIGIBLE"}:
            continue
        if "physical_ppa" in result.get("stages", {}):
            continue  # Only local synthesis evaluations trigger this sidecar.
        if result.get("candidate_id") != attempt.name:
            continue
        pair = (design_key, attempt.name)
        if pair in seen:
            raise ValueError(f"Duplicate verified candidate evaluation: {pair}")
        if result.get("formal_equivalence", {}).get("status") != "PROVED":
            continue
        if not all(
            result.get("stages", {}).get(name, {}).get("status") == "PASS" for name in GATES
        ):
            continue
        request = result.get("request", {})
        candidate_refs = request.get("candidate", {}).get("rtl_files", [])
        if len(candidate_refs) != 1:
            continue
        candidate = _under_repo(Path(candidate_refs[0]["path"]))
        if digest(candidate) != candidate_refs[0].get("sha256"):
            raise ValueError(f"Candidate changed since formal verification: {candidate}")
        options = designs[design_key]
        manifest = _under_repo(REPO / options["manifest"])
        pins = _under_repo(REPO / options["physical_pins"])
        seen.add(pair)
        found.append(
            Eligible(
                design_key,
                attempt.name,
                attempt.parent,
                candidate,
                path,
                digest(path),
                manifest,
                pins,
                options["testbench_top"],
                options["success_marker"],
            )
        )
    return found


def _run(
    args: list[str],
    *,
    cwd: Path,
    log: Path,
    timeout: int,
    environment: dict[str, str] | None = None,
) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("x", encoding="utf-8") as handle:
        handle.write("argv=" + json.dumps(args) + "\n")
        handle.flush()
        subprocess.run(
            args,
            cwd=cwd,
            stdout=handle,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=timeout,
            env=environment,
        )


def _git_rev(path: Path) -> str:
    return subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()


def tool_receipt(*, backend: str = "native") -> dict[str, dict[str, str]]:
    out = {}
    physical_tools = ("make", "openroad") if backend == "native" else ("docker",)
    for tool in (*physical_tools, "yosys", "iverilog", "vvp", "eqy"):
        exe = shutil.which(tool)
        if exe is None:
            raise FileNotFoundError(f"Missing {backend} backend prerequisite: {tool}")
        resolved = Path(exe).resolve(strict=True)
        out[tool] = {"path": str(resolved), "sha256": digest(resolved)}
    return out


def _stage_native(flow: Path, item: Eligible, pins: dict[str, Any]) -> dict[str, Any]:
    """Use native absolute paths, not Docker's /work bind-mount conventions."""
    design = pins["design"]
    name = design["id"]
    platform = pins["physical"]["platform"]
    base_dir = flow / "designs" / platform / name
    if base_dir.exists():
        raise FileExistsError(f"ORFS worktree was not clean: {base_dir}")
    base_dir.mkdir(parents=True)
    base_config = base_dir / "config.mk"
    base_sdc = base_dir / "constraint.sdc"
    shutil.copyfile(REPO / design["config"], base_config)
    shutil.copyfile(REPO / design["constraints"], base_sdc)
    created = [base_config, base_sdc]
    nicknames = {}
    for label, src in (
        ("baseline", REPO / design["rtl"]),
        ("candidate", item.candidate),
    ):
        nick = f"{name}_{label}"
        nicknames[label] = nick
        source_dir = flow / "designs" / "src" / nick
        config_dir = flow / "designs" / platform / nick
        source_dir.mkdir(parents=True, exist_ok=False)
        config_dir.mkdir(parents=True, exist_ok=False)
        target = source_dir / f"{design['top_module']}.v"
        shutil.copyfile(src, target)
        wrapper = config_dir / "config.mk"
        wrapper.write_text(
            f"include {base_config}\n"
            f"export DESIGN_NICKNAME = {nick}\n"
            f"export VERILOG_FILES = {target}\n"
            f"export SDC_FILE = {base_sdc}\n",
            encoding="utf-8",
        )
        created.extend((target, wrapper))
    return {
        "design_nicknames": nicknames,
        "input_sha256": {str(p.relative_to(flow)): digest(p) for p in created},
    }


def _install_synth_helper(flow: Path) -> Path:
    normalizer = flow / "rtlrecipe_normalize_mapped_netlist.py"
    shutil.copyfile(REPO / "scripts/physical/normalize_mapped_netlist.py", normalizer)
    # The checked-in helper uses a Docker-only /work path; stage a native
    # variant with the exact same normalizer, recording both hashes.
    synth = flow / "rtlrecipe_local_synth_compat.tcl"
    synth.write_text(
        "source $::env(SCRIPTS_DIR)/synth.tcl\n"
        f"puts [exec -- $::env(PYTHON_EXE) {{{normalizer}}} "
        "$::env(RESULTS_DIR)/1_2_yosys.v]\n",
        encoding="utf-8",
    )
    return synth


def evaluate(
    item: Eligible,
    *,
    orfs_checkout: Path,
    output_root: Path,
    timeout: int,
    threads: int,
    backend: str = "native",
) -> Path:
    """Run independent verification, matched ORFS implementations, raw comparison."""
    from rtlbaseline.backends.openroad import parse_openroad_artifact
    from rtlbaseline.backends.orfs_pair import _metric_values, _pins, prepare_pair
    from rtlbaseline.backends.physical_profiles import COMBINATIONAL_IO, get_profile, metrics_for
    from scripts.physical.combinational_cts import install as install_cts
    from scripts.physical.verify_candidate import validate_design_contract, verify_candidate

    receipt = output_root / item.design_key / item.candidate_id / "local_ppa.json"
    if receipt.is_file():
        previous = json.loads(receipt.read_text())
        if previous.get("evaluation_sha256") != item.evaluation_sha256 or previous.get(
            "candidate_sha256"
        ) != digest(item.candidate):
            raise ValueError(f"Existing physical result has conflicting inputs: {receipt}")
        print(f"SKIP completed: {item.design_key}/{item.candidate_id}", flush=True)
        return receipt

    if _git_rev(orfs_checkout) != tomllib.loads(item.pins.read_text())["source"]["commit"]:
        raise ValueError("ORFS source revision differs from pinned commit")
    # Preflight *before* creating the immutable work directory.
    _pins(REPO, orfs_checkout / "flow", item.pins.relative_to(REPO))
    if backend == "native":
        provenance = {"tools": tool_receipt(backend="native"), "execution_backend": "native_orfs"}
    elif backend == "docker":
        docker = shutil.which("docker")
        if docker is None:
            raise FileNotFoundError("Docker CLI unavailable on this host")
        provenance = {
            "tools": tool_receipt(backend="docker"),
            "execution_backend": "docker_orfs",
        }
    else:
        raise ValueError(f"Unsupported local PPA backend: {backend}")

    job_root = receipt.parent
    if job_root.exists():
        raise FileExistsError(f"Incomplete PPA work directory, inspect before resuming: {job_root}")
    job_root.mkdir(parents=True, exist_ok=False)
    evidence = job_root / "physical-evidence"
    evidence.mkdir()
    with item.pins.open("rb") as handle:
        pinned = tomllib.load(handle)
    contract = validate_design_contract(REPO, manifest_path=item.manifest, pins_file=item.pins)
    if contract["design_id"] != pinned["design"]["id"]:
        raise ValueError("Manifest and ORFS design identities disagree")
    if _git_rev(orfs_checkout) != pinned["source"]["commit"]:
        raise ValueError("Local ORFS source revision differs from pinned commit")

    _run(
        [
            "git",
            "-C",
            str(orfs_checkout),
            "worktree",
            "add",
            "--detach",
            str(job_root / "OpenROAD-flow-scripts"),
            pinned["source"]["commit"],
        ],
        cwd=REPO,
        log=job_root / "git_worktree.log",
        timeout=timeout,
    )
    flow = job_root / "OpenROAD-flow-scripts" / "flow"
    # Check actual Liberty and pinned physical contracts before running tools.
    pins, hashes = _pins(REPO, flow, item.pins.relative_to(REPO))
    profile = get_profile(pins)

    verification = verify_candidate(
        repo_root=REPO,
        candidate=item.candidate.relative_to(REPO),
        output_dir=evidence / "verification",
        testbench_top=item.testbench_top,
        success_marker=item.success_marker,
        manifest_path=item.manifest,
        pins_file=item.pins,
    )
    if verification.get("status") != "PASS":
        raise ValueError("Independent physical-admission verification failed")
    if digest(item.evaluation) != item.evaluation_sha256:
        raise ValueError("Original verified evaluation changed during execution")

    if profile == COMBINATIONAL_IO:
        install_cts(pins=item.pins, flow=flow, evidence=evidence / "cts-compat.json")
        shutil.copyfile(flow / "scripts/cts.tcl", evidence / "cts-stage.tcl")

    if backend == "docker":
        image = pins["container"]["image"]
        _run(["docker", "pull", image], cwd=REPO, log=job_root / "docker_pull.log", timeout=timeout)
        # Never substitute the mutable latest tag for a pinned digest.
        repo_digests = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", image],
            text=True,
            timeout=120,
        )
        if image not in json.loads(repo_digests):
            raise ValueError("Container image was not resolved to the pinned digest")
        staging = prepare_pair(
            repo_root=REPO,
            flow_dir=flow,
            candidate=item.candidate.relative_to(REPO),
            verification_path=evidence / "verification" / "verification.json",
            output_path=evidence / "inputs.json",
            pins_file=item.pins.relative_to(REPO),
        )
        shutil.copyfile(
            REPO / "scripts/physical/synth_compat.tcl",
            flow / "rtlrecipe_synth_compat.tcl",
        )
        shutil.copyfile(
            REPO / "scripts/physical/normalize_mapped_netlist.py",
            flow / "rtlrecipe_normalize_mapped_netlist.py",
        )
        synth = flow / "rtlrecipe_synth_compat.tcl"
    else:
        staging = _stage_native(flow, item, pins)
        synth = _install_synth_helper(flow)

    metadata = {
        "schema_version": "rtlrecipe.local_ppa.v1",
        "execution_backend": provenance["execution_backend"],
        "source_commit": _git_rev(orfs_checkout),
        "execution_provenance": provenance,
        "pinned_container_image": pins["container"]["image"],
        "manifest_sha256": digest(item.manifest),
        "pins_sha256": hashes["pins"],
        "golden_sha256": hashes["golden"],
        "candidate_sha256": digest(item.candidate),
        "evaluation_sha256": item.evaluation_sha256,
        "liberty_sha256": hashes["liberty"],
        "staging": staging,
        "synth_helper_sha256": digest(synth),
        "normalizer_sha256": digest(flow / "rtlrecipe_normalize_mapped_netlist.py"),
        "container_executed": backend == "docker",
    }
    (evidence / "local_inputs.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    for label, nick in staging["design_nicknames"].items():
        config = flow / "designs" / pins["physical"]["platform"] / nick / "config.mk"
        if backend == "docker":
            args = [
                "bash",
                "util/docker_shell",
                "make",
                f"DESIGN_CONFIG=/work/designs/{pins['physical']['platform']}/{nick}/config.mk",
                "SYNTH_SCRIPT=/work/rtlrecipe_synth_compat.tcl",
            ]
            if profile == COMBINATIONAL_IO:
                args.append("SCRIPTS_DIR=/work/scripts")
            runtime = {**os.environ, "OR_IMAGE": pins["container"]["image"]}
        else:
            args = [
                "make",
                f"-j{threads}",
                f"DESIGN_CONFIG={config}",
                f"SYNTH_SCRIPT={synth}",
                f"PYTHON_EXE={sys.executable}",
            ]
            if profile == COMBINATIONAL_IO:
                args.append(f"SCRIPTS_DIR={flow / 'scripts'}")
            runtime = None
        _run(
            args,
            cwd=flow,
            log=job_root / f"{label}.stdout.log",
            timeout=timeout,
            environment=runtime,
        )
    metrics = metrics_for(profile)
    parsed = {
        label: parse_openroad_artifact(
            flow,
            top_module=pins["design"]["top_module"],
            design_nickname=nick,
            platform=pins["physical"]["platform"],
            flow_variant=pins["physical"]["flow_variant"],
            physical_profile=profile,
            # Deliberately no GitHub run or executed container-image claim.
        )
        for label, nick in staging["design_nicknames"].items()
    }
    physical_pass = all(
        item["physical_ppa"]["status"] == "PASS"
        and item["physical_ppa"].get("physical_profile", "single_clock") == profile
        and math.isclose(
            item["physical_ppa"]["clock_period_ns"],
            pins["physical"]["clock_period_ns"],
            abs_tol=1e-9,
        )
        and item["power"]["status"] == "ESTIMATED"
        and item["power"]["activity_annotated"] is False
        for item in parsed.values()
    )
    comparison: dict[str, Any] = {}
    if physical_pass:
        before, after = (
            _metric_values(parsed[label], metrics) for label in ("baseline", "candidate")
        )
        comparison = {
            name: {
                "baseline": before[name],
                "candidate": after[name],
                "absolute_change": after[name] - before[name],
                "relative_change_pct": (
                    100 * (after[name] - before[name]) / before[name] if before[name] else None
                ),
                "unit": definition[0],
                "endpoint": definition[1],
                "method": definition[2],
            }
            for name, definition in metrics.items()
        }

    payload = {
        **metadata,
        "status": "PHYSICAL_PASS" if physical_pass else "PHYSICAL_GATES_FAILED",
        "physical_profile": profile,
        "metrics": comparison,
        "physical_evidence": parsed,
        "promotion_eligible": False,
        "note": (
            "Local physical measurement only. Not Coordinator-attached; "
            "requires independent local-evidence replay before promotion."
        ),
    }
    receipt.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(f"PPA {payload['status']}: {item.design_key}/{item.candidate_id}", flush=True)
    return receipt


def main() -> int:
    global REPO
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-root", type=Path, help="Original same-machine experiment root")
    parser.add_argument("--imported-root", type=Path, help="Hash-verified local candidate imports")
    parser.add_argument(
        "--source-repo",
        type=Path,
        default=REPO,
        help="Repository containing the immutable original trials and candidates; "
        "may differ from the PPA runner worktree",
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--orfs-checkout", type=Path)
    parser.add_argument("--output-root", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--doctor", action="store_true")
    parser.add_argument("--backend", choices=("native", "docker"), default="native")
    parser.add_argument("--watch-seconds", type=int, default=0)
    parser.add_argument("--timeout-seconds", type=int, default=7200)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    # Allow the sidecar runner to live in an isolated Git worktree while
    # reading verified candidate artifacts from the original experiment tree.
    # This does not copy, rewrite, or relabel historical evidence.
    REPO = args.source_repo.resolve(strict=True)
    if not (REPO / "configs" / "toolchains").is_dir():
        parser.error("--source-repo must point to the RTLRecipe source checkout")
    if args.results_root is None and args.imported_root is None:
        parser.error("Specify --results-root and/or --imported-root")
    if args.watch_seconds < 0 or args.timeout_seconds <= 0 or not 1 <= args.threads <= 64:
        parser.error("Invalid timeout, polling interval or thread count")
    if args.execute and (args.orfs_checkout is None or args.output_root is None):
        parser.error("--execute needs --orfs-checkout and --output-root")
    if args.execute:
        output = args.output_root.resolve()
        for input_root in (args.results_root, args.imported_root):
            if input_root is None:
                continue
            source = input_root.resolve(strict=True)
            if not source.is_relative_to(REPO):
                parser.error("Execution source must be within the local --source-repo")
            if output == source or output.is_relative_to(source) or source.is_relative_to(output):
                parser.error("PPA output must be separate from the candidate source tree")
    plan = _read_settings(args.config)
    if args.doctor:
        from rtlbaseline.backends.orfs_pair import _pins

        if args.orfs_checkout is None:
            parser.error("--doctor requires --orfs-checkout")
        checkout = args.orfs_checkout.resolve(strict=True)
        versions = tool_receipt(backend=args.backend)
        for design in _config_map(plan).values():
            pins = _under_repo(REPO / design["physical_pins"])
            _pins(REPO, checkout / "flow", pins.relative_to(REPO))
        print("LOCAL_ORFS_PREFLIGHT_PASS", json.dumps(versions, sort_keys=True))
        return 0
    from scripts.physical.ppa_exchange import imported_candidates

    while True:
        eligible = []
        if args.results_root is not None:
            eligible.extend(scan(args.results_root, plan))
        if args.imported_root is not None:
            eligible.extend(imported_candidates(repo=REPO, incoming=args.imported_root, plan=plan))
        print(f"VERIFIED_CANDIDATES={len(eligible)}", flush=True)
        for item in eligible:
            print(f"  {item.design_key} candidate={item.candidate_id}", flush=True)
            if args.execute:
                target = args.output_root.resolve() / item.design_key / item.candidate_id
                if target.exists() and not (target / "local_ppa.json").is_file():
                    print(f"BLOCKED retained incomplete physical run: {target}", flush=True)
                    continue
                try:
                    evaluate(
                        item,
                        orfs_checkout=args.orfs_checkout.resolve(strict=True),
                        output_root=args.output_root.resolve(),
                        timeout=args.timeout_seconds,
                        threads=args.threads,
                        backend=args.backend,
                    )
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    print(
                        f"BLOCKED {item.design_key}/{item.candidate_id}: "
                        f"{type(exc).__name__}: {exc}",
                        flush=True,
                    )
                    # On a physical failure, retain the original run directory
                    # for inspection; do not overwrite it on the next poll.
                    # Try other independent designs instead of aborting the batch.
        if not args.watch_seconds:
            break
        time.sleep(args.watch_seconds)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
