"""Pinned paired ORFS physical evaluation with independent RTL correctness gates.

A frozen profile selects the metric set. The sequential five-metric contract
remains unchanged for MAC/Counter12. A clockless combinational circuit uses
post-route area, constrained virtual I/O setup WNS and estimated power.
"""

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

from rtlbaseline.backends.base import sha256_file
from rtlbaseline.backends.cdc_physical import HOOK, MULTI_CLOCK, validate_identity
from rtlbaseline.backends.openroad import parse_openroad_artifact
from rtlbaseline.backends.physical_profiles import (
    COMBINATIONAL_IO,
    SEQUENTIAL_METRICS,
    get_profile,
    metrics_for,
    validate_sdc,
)

GATES = ("compilation", "functional_simulation", "formal_equivalence", "generic_synthesis")
METRICS = SEQUENTIAL_METRICS


def _json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return data


def _write_new(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")


def _root_file(root: Path, name: str) -> Path:
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Unsafe repository-relative path: {name}")
    path = root / relative
    if path.is_symlink():
        raise ValueError(f"Symlink inputs are not allowed: {name}")
    path = path.resolve(strict=True)
    if not path.is_file() or not path.is_relative_to(root):
        raise ValueError(f"Not a file inside repository: {name}")
    return path


def _git_head(orfs_repo: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(orfs_repo), "rev-parse", "HEAD"], text=True
    ).strip()


def _pins(
    repo: Path,
    flow: Path,
    pins_file: str | Path | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    if pins_file is None:
        pins_path = _root_file(repo, "configs/toolchains/openroad_orfs.toml")
    else:
        relative = Path(pins_file)
        if relative.suffix != ".toml":
            raise ValueError("ORFS pins must be a repository-relative TOML file")
        pins_path = _root_file(repo, str(relative))
    with pins_path.open("rb") as handle:
        pins = tomllib.load(handle)
    profile = get_profile(pins)
    design = pins["design"]
    if not re.fullmatch(r"[A-Za-z0-9_]+", design["id"]):
        raise ValueError("Unsafe ORFS design identifier")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", design["top_module"]):
        raise ValueError("Unsafe ORFS top module")
    if pins["source"]["commit"] != _git_head(flow.parent):
        raise ValueError("ORFS checkout does not match pinned commit")
    if not re.fullmatch(r"openroad/orfs@sha256:[0-9a-f]{64}", pins["container"]["image"]):
        raise ValueError("ORFS image must be pinned by digest")
    if pins["physical"]["platform"] != "sky130hd":
        raise ValueError("This ORFS adapter currently supports sky130hd only")
    if pins["physical"]["flow_variant"] != "base":
        raise ValueError("This ORFS adapter currently supports base variant only")
    golden = _root_file(repo, design["rtl"])
    if sha256_file(golden) != design["rtl_sha256"]:
        raise ValueError("Golden RTL differs from pinned reference")
    config = _root_file(repo, design["config"])
    sdc = _root_file(repo, design["constraints"])
    validate_sdc(
        profile,
        sdc,
        pins["physical"]["clock_period_ns"],
        legacy_untyped="profile" not in pins["physical"],
    )
    liberty = (flow.parent / pins["technology"]["liberty_relative_path"]).resolve(strict=True)
    if not liberty.is_file() or not liberty.is_relative_to(flow.parent):
        raise ValueError("Pinned Liberty is outside ORFS")
    if sha256_file(liberty) != pins["technology"]["liberty_sha256"]:
        raise ValueError("Pinned Liberty SHA-256 mismatch")
    hashes = {
        "pins": sha256_file(pins_path),
        "golden": sha256_file(golden),
        "config": sha256_file(config),
        "sdc": sha256_file(sdc),
        "liberty": sha256_file(liberty),
    }
    if "bundle_manifest" in design:
        from scripts.physical.verify_candidate import validate_design_contract

        bundle_manifest = _root_file(repo, design["bundle_manifest"])
        validate_design_contract(repo, manifest_path=bundle_manifest, pins_file=pins_path)
        hashes["bundle_manifest"] = sha256_file(bundle_manifest)
        hashes["bundle_backend"] = sha256_file(_root_file(repo, "rtlbaseline/sv_bundle.py"))
    if profile == MULTI_CLOCK:
        hashes["cdc_hook"] = sha256_file(_root_file(repo, HOOK))
        hashes["cdc_backend"] = sha256_file(
            _root_file(repo, "rtlbaseline/backends/cdc_physical.py")
        )
    if profile == COMBINATIONAL_IO:
        adapter = _root_file(repo, "scripts/physical/combinational_cts.py")
        hashes["cts_adapter"] = sha256_file(adapter)
    return pins, hashes


def _settings(pins: dict[str, Any], hashes: dict[str, str]) -> str:
    parameters = {
        "orfs_commit": pins["source"]["commit"],
        "container_image": pins["container"]["image"],
        "platform": pins["physical"]["platform"],
        "variant": pins["physical"]["flow_variant"],
        "clock_period_ns": pins["physical"]["clock_period_ns"],
        "corner": pins["technology"]["corner"],
        "config_sha256": hashes["config"],
        "sdc_sha256": hashes["sdc"],
        "liberty_sha256": hashes["liberty"],
    }
    if "bundle_manifest" in hashes:
        parameters.update(
            bundle_manifest=hashes["bundle_manifest"],
            bundle_backend=hashes["bundle_backend"],
            frontend="slang_rtlil_verilog_eqy_v1",
        )
    if get_profile(pins) == MULTI_CLOCK:
        parameters.update(
            physical_profile=MULTI_CLOCK,
            clocks_ns=pins["physical"]["clocks_ns"],
            cdc_max_delay_ns=pins["physical"]["cdc_max_delay_ns"],
            clock_relationship=pins["physical"]["clock_relationship"],
            qualification_policy=pins["physical"]["qualification_policy"],
            cdc_hook_sha256=hashes["cdc_hook"],
            cdc_backend_sha256=hashes["cdc_backend"],
        )
    if get_profile(pins) == COMBINATIONAL_IO:
        parameters["physical_profile"] = COMBINATIONAL_IO
        parameters["cts_adapter_sha256"] = hashes["cts_adapter"]
    return hashlib.sha256(
        json.dumps(parameters, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _relative_candidate(repo: Path, candidate: str | Path) -> tuple[Path, str]:
    supplied = Path(candidate)
    if supplied.is_absolute() or ".." in supplied.parts or supplied.suffix != ".v":
        raise ValueError("Candidate must be a repository-relative .v file")
    selected = _root_file(repo, str(supplied))
    return selected, str(selected.relative_to(repo))


def prepare_pair(
    *,
    repo_root: str | Path,
    flow_dir: str | Path,
    candidate: str | Path,
    verification_path: str | Path,
    output_path: str | Path,
    pins_file: str | Path | None = None,
) -> dict[str, Any]:
    """Stage baseline and candidate with identical frozen physical settings."""
    repo = Path(repo_root).resolve(strict=True)
    flow = Path(flow_dir).resolve(strict=True)
    pins, hashes = _pins(repo, flow, pins_file)
    selected, candidate_rel = _relative_candidate(repo, candidate)
    verification = _json(Path(verification_path).resolve(strict=True))
    candidate_hash = sha256_file(selected)
    if get_profile(pins) == MULTI_CLOCK:
        validate_identity(hashes["golden"], candidate_hash)
    if (
        verification.get("status") != "PASS"
        or verification.get("candidate_sha256") != candidate_hash
        or verification.get("golden_sha256") != hashes["golden"]
        or not isinstance(verification.get("stages"), dict)
        or any(verification["stages"].get(gate, {}).get("status") != "PASS" for gate in GATES)
    ):
        raise ValueError("Candidate lacks passing, matching OSS CAD verification evidence")
    design = pins["design"]
    if design["id"] != "counter_12" and verification.get("schema_version") != "1.1":
        raise ValueError("Non-legacy designs require a hash-bound version 1.1 verification receipt")
    if verification.get("schema_version") == "1.1":
        from scripts.physical.verify_candidate import validate_design_contract

        contract = validate_design_contract(
            repo,
            manifest_path=verification["manifest_path"],
            pins_file=str(pins_file or "configs/toolchains/openroad_orfs.toml"),
        )
        if (
            verification.get("design_contract") != contract
            or verification.get("candidate_path") != candidate_rel
            or verification.get("design_id") != design["id"]
            or verification.get("top_module") != design["top_module"]
            or verification.get("pins_sha256") != hashes["pins"]
            or verification.get("manifest_sha256") != contract["manifest_sha256"]
            or verification.get("testbench_sha256") != contract["testbench_sha256"]
        ):
            raise ValueError("Verification receipt differs from frozen design contract")
    platform = pins["physical"]["platform"]
    base_config = flow / "designs" / platform / design["id"]
    base_source = flow / "designs" / "src" / design["id"]
    base_config.mkdir(parents=True, exist_ok=False)
    base_source.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(repo / design["config"], base_config / "config.mk")
    shutil.copyfile(repo / design["constraints"], base_config / "constraint.sdc")

    bridge = {}
    bundle = None
    if "bundle_manifest" in design:
        from rtlbaseline.config import load_design
        from rtlbaseline.sv_bundle import export_orfs_verilog, replace_editable

        bundle = load_design(repo / design["bundle_manifest"])
        if verification.get("manifest_sha256") != hashes["bundle_manifest"]:
            raise ValueError("Physical bundle verification refers to a different manifest")
    top_filename = f"{design['top_module']}.v"
    for label, rtl in (("baseline", repo / design["rtl"]), ("candidate", selected)):
        nickname = f"{design['id']}_{label}"
        source_dir = flow / "designs" / "src" / nickname
        config_dir = flow / "designs" / platform / nickname
        source_dir.mkdir(parents=True, exist_ok=False)
        config_dir.mkdir(parents=True, exist_ok=False)
        if bundle is None:
            shutil.copyfile(rtl, source_dir / top_filename)
        else:
            config = bundle if label == "baseline" else replace_editable(bundle, selected)
            bridge[label] = export_orfs_verilog(
                config,
                source_dir / top_filename,
                Path(output_path).resolve().parent / "bundle_bridge" / label,
            )
        wrapper = (
            f"include /work/designs/{platform}/{design['id']}/config.mk\n"
            f"export DESIGN_NICKNAME = {nickname}\n"
            f"export VERILOG_FILES = /work/designs/src/{nickname}/{top_filename}\n"
            f"export SDC_FILE = /work/designs/{platform}/{design['id']}/constraint.sdc\n"
        )
        (config_dir / "config.mk").write_text(wrapper, encoding="utf-8")

    staged_inputs = [base_config / "config.mk", base_config / "constraint.sdc"]
    if get_profile(pins) == MULTI_CLOCK:
        hook = base_config / "cdc_post_route.tcl"
        shutil.copyfile(repo / HOOK, hook)
        staged_inputs.append(hook)
    for label in ("baseline", "candidate"):
        nickname = f"{design['id']}_{label}"
        staged_inputs.extend(
            [
                flow / "designs" / platform / nickname / "config.mk",
                flow / "designs" / "src" / nickname / top_filename,
            ]
        )

    record = {
        "schema_version": "1.0",
        "status": "PREPARED",
        "design_id": design["id"],
        "top_module": design["top_module"],
        "physical_profile": get_profile(pins),
        "candidate_path": candidate_rel,
        "golden_rtl_sha256": hashes["golden"],
        "candidate_rtl_sha256": candidate_hash,
        "verification_sha256": sha256_file(verification_path),
        "settings_sha256": _settings(pins, hashes),
        "source_commit": pins["source"]["commit"],
        "container_image": pins["container"]["image"],
        "input_hashes": hashes,
        **({"bundle_bridge": bridge} if bridge else {}),
        "staged_inputs_sha256": {
            str(path.relative_to(flow)): sha256_file(path) for path in staged_inputs
        },
        "pins_file": str(pins_file or "configs/toolchains/openroad_orfs.toml"),
        "platform": platform,
        "flow_variant": pins["physical"]["flow_variant"],
        "clock_period_ns": pins["physical"]["clock_period_ns"],
        "liberty_sha256": pins["technology"]["liberty_sha256"],
        "design_nicknames": {
            "baseline": f"{design['id']}_baseline",
            "candidate": f"{design['id']}_candidate",
        },
    }
    _write_new(Path(output_path), record)
    return record


def _metric_values(
    result: dict[str, Any],
    metrics: dict[str, tuple[str, str, str]] = METRICS,
) -> dict[str, float]:
    physical = result["physical_ppa"]
    power = result["power"]
    values = {key: physical.get(key) for key in metrics if key != "estimated_power_mw"}
    if "estimated_power_mw" in metrics:
        values["estimated_power_mw"] = power.get("power_mw")
    for key, value in values.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError(f"Missing or invalid physical metric: {key}")
    return {name: float(value) for name, value in values.items()}


def compare_pair(
    *,
    repo_root: str | Path,
    flow_dir: str | Path,
    manifest_path: str | Path,
    verification_path: str | Path,
    output_path: str | Path,
    run_id: str | None = None,
    repo_commit: str | None = None,
    pins_file: str | Path | None = None,
) -> dict[str, Any]:
    """Independently parse both routed implementations; compare required metrics."""
    repo = Path(repo_root).resolve(strict=True)
    flow = Path(flow_dir).resolve(strict=True)
    pins, hashes = _pins(repo, flow, pins_file)
    profile = get_profile(pins)
    metrics_contract = metrics_for(profile)
    manifest = _json(Path(manifest_path).resolve(strict=True))
    selected, candidate_rel = _relative_candidate(repo, manifest["candidate_path"])
    if (
        manifest["status"] != "PREPARED"
        or manifest["design_id"] != pins["design"]["id"]
        or manifest["top_module"] != pins["design"]["top_module"]
        or manifest["platform"] != pins["physical"]["platform"]
        or manifest["flow_variant"] != pins["physical"]["flow_variant"]
        or manifest["clock_period_ns"] != pins["physical"]["clock_period_ns"]
        or manifest["design_nicknames"]
        != {label: f"{pins['design']['id']}_{label}" for label in ("baseline", "candidate")}
        or manifest.get("physical_profile", "single_clock") != profile
        or manifest["golden_rtl_sha256"] != hashes["golden"]
        or manifest["candidate_rtl_sha256"] != sha256_file(selected)
        or manifest["candidate_path"] != candidate_rel
        or manifest["input_hashes"] != hashes
        or manifest.get("pins_file", "configs/toolchains/openroad_orfs.toml")
        != str(pins_file or "configs/toolchains/openroad_orfs.toml")
        or manifest["settings_sha256"] != _settings(pins, hashes)
        or manifest["verification_sha256"] != sha256_file(verification_path)
        or manifest["source_commit"] != pins["source"]["commit"]
        or manifest["container_image"] != pins["container"]["image"]
    ):
        raise ValueError("Pinned paired-run inputs or verification evidence changed")
    if profile == MULTI_CLOCK:
        validate_identity(hashes["golden"], sha256_file(selected))
        hook_rel = (
            f"designs/{pins['physical']['platform']}/{pins['design']['id']}/cdc_post_route.tcl"
        )
        if (
            manifest.get("staged_inputs_sha256", {}).get(hook_rel) != hashes["cdc_hook"]
            or sha256_file(_root_file(flow, hook_rel)) != hashes["cdc_hook"]
        ):
            raise ValueError("Staged CDC timing hook differs from pinned source")
    for name, expected in manifest.get("staged_inputs_sha256", {}).items():
        if sha256_file(_root_file(flow, name)) != expected:
            raise ValueError("Staged physical configuration or RTL changed after preparation")
    top_filename = f"{pins['design']['top_module']}.v"
    for label, expected in (
        ("baseline", hashes["golden"]),
        ("candidate", manifest["candidate_rtl_sha256"]),
    ):
        staged = flow / "designs" / "src" / manifest["design_nicknames"][label] / top_filename
        if "bundle_manifest" in hashes:
            from rtlbaseline.config import load_design

            bundle = load_design(repo / pins["design"]["bundle_manifest"]).bundle
            bridge = manifest.get("bundle_bridge", {}).get(label, {})
            expected_inputs = dict(bundle.pins)
            expected_inputs[bundle.editable] = expected
            if (
                bridge.get("status") != "PROVED"
                or bridge.get("method") != "slang_rtlil_verilog_eqy_v1"
                or bridge.get("manifest_sha256") != hashes["bundle_manifest"]
                or bridge.get("staged_input_sha256") != expected_inputs
            ):
                raise ValueError(
                    "Staged bundle bridge is not bound to the verified source inventory"
                )
            expected = bridge["output_sha256"]
        if sha256_file(staged) != expected:
            raise ValueError(f"Staged {label} RTL differs from verified input")
    if "bundle_manifest" in hashes:
        versions = {
            entry.get("frontend_tool_version") for entry in manifest["bundle_bridge"].values()
        }
        if len(versions) != 1 or None in versions or "" in versions:
            raise ValueError("Bundle physical frontend versions differ or are missing")
    results = {
        label: parse_openroad_artifact(
            flow,
            top_module=manifest["top_module"],
            design_nickname=manifest["design_nicknames"][label],
            platform=manifest["platform"],
            flow_variant=manifest["flow_variant"],
            run_id=run_id,
            source_commit_sha=repo_commit,
            container_image=manifest["container_image"],
            physical_profile=profile,
        )
        for label in ("baseline", "candidate")
    }
    clock = manifest["clock_period_ns"]
    physical_pass = all(
        item["physical_ppa"]["status"] == "PASS"
        and item["physical_ppa"].get("physical_profile", "single_clock") == profile
        and math.isclose(item["physical_ppa"]["clock_period_ns"], clock, abs_tol=1e-9)
        and item["power"]["status"] == "ESTIMATED"
        and item["power"]["activity_annotated"] is False
        for item in results.values()
    )
    metrics = {}
    if physical_pass:
        before, after = (
            _metric_values(results[label], metrics_contract) for label in ("baseline", "candidate")
        )
        for key, (unit, endpoint, method) in metrics_contract.items():
            base, cand = before[key], after[key]
            metrics[key] = {
                "status": "COMPARABLE",
                "baseline": base,
                "candidate": cand,
                "absolute_change": cand - base,
                "relative_change_pct": (100 * (cand - base) / base if base != 0 else None),
                "unit": unit,
                "endpoint": endpoint,
                "method": method,
                "settings_sha256": manifest["settings_sha256"],
            }
    else:
        metrics = {
            key: {
                "status": "NOT_COMPARABLE",
                "reason": "One physical run failed or settings mismatched",
            }
            for key in metrics_contract
        }
    record = {
        "schema_version": "1.0",
        "status": "PASS" if physical_pass else "FAIL",
        "design_id": manifest["design_id"],
        "physical_profile": profile,
        "candidate_path": candidate_rel,
        "golden_rtl_sha256": hashes["golden"],
        "candidate_rtl_sha256": manifest["candidate_rtl_sha256"],
        "settings_sha256": manifest["settings_sha256"],
        "run_id": run_id,
        "repo_commit": repo_commit,
        "verification_sha256": manifest["verification_sha256"],
        "manifest_sha256": sha256_file(manifest_path),
        "container_image": manifest["container_image"],
        "orfs_commit": manifest["source_commit"],
        "metrics": metrics,
        "physical_evidence": results,
        **(
            {
                "qualification_only": True,
                "clock_period_ns_by_port": pins["physical"]["clocks_ns"],
                "cdc_qualification": {
                    label: {
                        "status": item["physical_ppa"]["cdc_qualification"]["status"],
                        "register_bits_by_clock": item["physical_ppa"]["cdc_qualification"][
                            "register_bits_by_clock"
                        ],
                        "crossing_bit_counts": {
                            n: len(rows)
                            for n, rows in item["physical_ppa"]["cdc_qualification"][
                                "crossing_bits"
                            ].items()
                        },
                        "sta_sha256": item["physical_ppa"]["evidence"]["cdc_sta"]["sha256"],
                        "spef_sha256": item["physical_ppa"]["evidence"]["final_spef"]["sha256"],
                    }
                    for label, item in results.items()
                },
            }
            if profile == MULTI_CLOCK
            else {}
        ),
        **({"bundle_bridge": manifest["bundle_bridge"]} if "bundle_manifest" in hashes else {}),
        "energy": {
            "status": "NOT_MEASURED",
            "reason": "No annotated activity or operation energy model",
        },
    }
    _write_new(Path(output_path), record)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="Pinned, evidence-gated ORFS paired PPA")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "compare"):
        command = sub.add_parser(name)
        command.add_argument("--repo", required=True)
        command.add_argument("--flow", required=True)
        command.add_argument("--verification", required=True)
        command.add_argument("--output", required=True)
        command.add_argument("--pins", help="Repo-relative pinned ORFS TOML")
        if name == "prepare":
            command.add_argument("--candidate", required=True)
        else:
            command.add_argument("--manifest", required=True)
            command.add_argument("--run-id")
            command.add_argument("--repo-commit")
    args = parser.parse_args()
    if args.command == "prepare":
        record = prepare_pair(
            repo_root=args.repo,
            flow_dir=args.flow,
            candidate=args.candidate,
            verification_path=args.verification,
            output_path=args.output,
            pins_file=args.pins,
        )
    else:
        record = compare_pair(
            repo_root=args.repo,
            flow_dir=args.flow,
            manifest_path=args.manifest,
            verification_path=args.verification,
            output_path=args.output,
            run_id=args.run_id,
            repo_commit=args.repo_commit,
            pins_file=args.pins,
        )
    print(json.dumps({"status": record["status"], "output": args.output}, sort_keys=True))
    return 0 if record["status"] in ("PREPARED", "PASS") else 1


if __name__ == "__main__":
    raise SystemExit(main())
