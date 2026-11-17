"""Independently replay a pinned paired OpenROAD artifact, fail closed.

Replay re-parses original STA, routing, LEC and power evidence. It cannot
promote a candidate based only on an uploaded comparison.json. Physical
profiles are frozen in pins and tied to the settings SHA-256.
"""

import json
import math
import re
import tomllib
from pathlib import Path
from typing import Any

from agents.context import artifact_ref, sha256_file
from agents.schemas import (
    ArtifactRef,
    EvaluationRequest,
    MetricComparison,
    MetricResult,
    PPAComparison,
    StageResult,
)
from rtlbaseline.backends.openroad import parse_openroad_artifact
from rtlbaseline.backends.orfs_pair import GATES, _settings
from rtlbaseline.backends.physical_profiles import (
    COMBINATIONAL_IO,
    get_profile,
    metrics_for,
    validate_sdc,
)
from scripts.physical.combinational_cts import (
    ORIGINAL,
    PINNED_CTS_BLOB_SHA,
    REPLACEMENT,
    git_blob_sha,
)


class PhysicalEvidenceError(ValueError):
    """A physical claim is missing, tampered with or inconsistent with frozen RTL."""


def _read_dict(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise PhysicalEvidenceError(f"Missing or unsafe evidence file: {path}")
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise PhysicalEvidenceError(f"Invalid JSON evidence: {path}") from exc
    if not isinstance(result, dict):
        raise PhysicalEvidenceError(f"Expected a JSON object: {path}")
    return result


def _match(actual: Any, expected: Any, label: str) -> None:
    if actual != expected:
        raise PhysicalEvidenceError(f"{label} mismatch")


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise PhysicalEvidenceError(f"Invalid numeric evidence: {label}")
    return float(value)


def _equal_numeric(actual: Any, expected: Any, label: str) -> None:
    left = _number(actual, label)
    right = _number(expected, label)
    if not math.isclose(left, right, rel_tol=1e-10, abs_tol=1e-10):
        raise PhysicalEvidenceError(f"Physical measurement mismatch: {label}")


def _validate_pins(
    request: EvaluationRequest, pins_path: Path
) -> tuple[dict[str, Any], dict[str, str], str]:
    path = pins_path.resolve(strict=True)
    if pins_path.is_symlink():
        raise PhysicalEvidenceError("ORFS pin file must not be a symlink")
    if (
        not re.fullmatch(r"[A-Za-z0-9_.-]+\.toml", path.name)
        or path.parent.name != "toolchains"
        or path.parent.parent.name != "configs"
    ):
        raise PhysicalEvidenceError("Expected frozen configs/toolchains/*.toml physical pin file")
    with path.open("rb") as handle:
        pins = tomllib.load(handle)
    profile = get_profile(pins)
    design = pins["design"]
    if len(request.design_context.golden_rtl_files) != 1:
        raise PhysicalEvidenceError("Paired PPA requires exactly one golden RTL")
    if len(request.candidate.rtl_files) != 1:
        raise PhysicalEvidenceError("Paired PPA currently requires exactly one candidate RTL")
    golden = request.design_context.golden_rtl_files[0]
    candidate = request.candidate.rtl_files[0]
    for label, ref in (("golden", golden), ("candidate", candidate)):
        source_path = Path(ref.path)
        if source_path.is_symlink():
            raise PhysicalEvidenceError(f"Unsafe {label} RTL symlink")
        source = source_path.resolve(strict=True)
        if not source.is_file():
            raise PhysicalEvidenceError(f"Unsafe {label} RTL")
        _match(sha256_file(source), ref.sha256, f"{label} source SHA-256")
    _match(request.design_context.design_id, design["id"], "design ID")
    _match(request.design_context.top_module, design["top_module"], "RTL top")
    _match(golden.sha256, design["rtl_sha256"], "golden pin")
    if not re.fullmatch(r"[0-9a-f]{40}", pins["source"]["commit"]):
        raise PhysicalEvidenceError("ORFS source must be pinned by commit")
    if not re.fullmatch(r"openroad/orfs@sha256:[0-9a-f]{64}", pins["container"]["image"]):
        raise PhysicalEvidenceError("ORFS container must be digest-pinned")
    if not re.fullmatch(r"[0-9a-f]{64}", pins["technology"]["liberty_sha256"]):
        raise PhysicalEvidenceError("Liberty must be SHA-256 pinned")
    if pins["physical"]["platform"] != "sky130hd" or pins["physical"]["flow_variant"] != "base":
        raise PhysicalEvidenceError("Unsupported physical platform or flow variant")
    repo_root = path.parents[2]
    hashes = {
        "pins": sha256_file(path),
        "golden": golden.sha256,
        "liberty": pins["technology"]["liberty_sha256"],
    }
    for key, field in (("config", "config"), ("sdc", "constraints")):
        relative = Path(design[field])
        if relative.is_absolute() or ".." in relative.parts:
            raise PhysicalEvidenceError(f"Unsafe pinned {field} path")
        original = repo_root / relative
        if original.is_symlink():
            raise PhysicalEvidenceError(f"Pinned {field} symlink is not allowed")
        source = original.resolve(strict=True)
        if not source.is_file() or not source.is_relative_to(repo_root):
            raise PhysicalEvidenceError(f"Pinned {field} file escaped repository")
        hashes[key] = sha256_file(source)
    validate_sdc(
        profile,
        repo_root / design["constraints"],
        pins["physical"]["clock_period_ns"],
        legacy_untyped="profile" not in pins["physical"],
    )
    if profile == COMBINATIONAL_IO:
        adapter = repo_root / "scripts" / "physical" / "combinational_cts.py"
        if adapter.is_symlink() or not adapter.is_file():
            raise PhysicalEvidenceError("Missing immutable combinational CTS helper")
        hashes["cts_adapter"] = sha256_file(adapter)
    return pins, hashes, _settings(pins, hashes)


def _validate_bundle(
    request: EvaluationRequest,
    report: dict[str, Any],
    root: Path,
    pins: dict[str, Any],
    hashes: dict[str, str],
    settings: str,
    testbench_top: str,
    success_marker: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    evidence = root / "physical-evidence"
    manifest_path = evidence / "inputs.json"
    verification_path = evidence / "verification" / "verification.json"
    manifest = _read_dict(manifest_path)
    verification = _read_dict(verification_path)
    candidate_hash = request.candidate.rtl_files[0].sha256
    golden_hash = request.design_context.golden_rtl_files[0].sha256
    profile = get_profile(pins)

    _match(report.get("schema_version"), "1.0", "paired report schema")
    _match(manifest.get("schema_version"), "1.0", "paired manifest schema")
    _match(report.get("physical_profile", "single_clock"), profile, "report profile")
    _match(manifest.get("physical_profile", "single_clock"), profile, "manifest profile")
    _match(report.get("design_id"), request.design_context.design_id, "paired design")
    _match(manifest.get("design_id"), request.design_context.design_id, "manifest design")
    _match(manifest.get("top_module"), request.design_context.top_module, "manifest top")
    _match(manifest.get("status"), "PREPARED", "prepared state")
    _match(verification.get("status"), "PASS", "OSS CAD verification")
    _match(verification.get("candidate_sha256"), candidate_hash, "verified candidate")
    _match(verification.get("golden_sha256"), golden_hash, "verified golden")
    _match(verification.get("testbench_top"), testbench_top, "verification testbench")
    _match(verification.get("success_marker"), success_marker, "verification oracle")
    gates = verification.get("stages")
    if not isinstance(gates, dict):
        raise PhysicalEvidenceError("Missing verification stage evidence")
    for gate in GATES:
        raw_gate = gates.get(gate)
        if not isinstance(raw_gate, dict):
            raise PhysicalEvidenceError(f"Missing verification gate: {gate}")
        _match(raw_gate.get("status"), "PASS", gate)
    claimed_hashes = manifest.get("input_hashes")
    if not isinstance(claimed_hashes, dict):
        raise PhysicalEvidenceError("Missing hash-bound ORFS input manifest")
    expected_hashes = dict(hashes)
    if "pins" not in claimed_hashes and pins["design"]["id"] == "counter_12":
        expected_hashes.pop("pins")
    for name, actual, expected in (
        ("candidate", report.get("candidate_rtl_sha256"), candidate_hash),
        ("golden", report.get("golden_rtl_sha256"), golden_hash),
        ("manifest candidate", manifest.get("candidate_rtl_sha256"), candidate_hash),
        ("manifest golden", manifest.get("golden_rtl_sha256"), golden_hash),
        ("verification hash", report.get("verification_sha256"), sha256_file(verification_path)),
        ("manifest hash", report.get("manifest_sha256"), sha256_file(manifest_path)),
        (
            "manifest verification",
            manifest.get("verification_sha256"),
            sha256_file(verification_path),
        ),
        ("paired settings", report.get("settings_sha256"), settings),
        ("manifest settings", manifest.get("settings_sha256"), settings),
        ("manifest input hashes", claimed_hashes, expected_hashes),
        ("container", report.get("container_image"), pins["container"]["image"]),
        ("manifest container", manifest.get("container_image"), pins["container"]["image"]),
        ("ORFS commit", report.get("orfs_commit"), pins["source"]["commit"]),
        ("manifest ORFS", manifest.get("source_commit"), pins["source"]["commit"]),
    ):
        _match(actual, expected, name)
    _match(report.get("candidate_path"), manifest.get("candidate_path"), "candidate path")
    _match(manifest.get("liberty_sha256"), hashes["liberty"], "Liberty pin")
    _match(manifest.get("platform"), pins["physical"]["platform"], "physical platform")
    _match(manifest.get("flow_variant"), pins["physical"]["flow_variant"], "physical variant")
    _equal_numeric(manifest.get("clock_period_ns"), pins["physical"]["clock_period_ns"], "clock")
    if not isinstance(report.get("run_id"), str) or not report["run_id"].isdigit():
        raise PhysicalEvidenceError("Physical comparison requires a GitHub Actions run ID")
    if not isinstance(report.get("repo_commit"), str) or not re.fullmatch(
        r"[0-9a-f]{40}", report["repo_commit"]
    ):
        raise PhysicalEvidenceError("Physical comparison requires the exact RTLOpt commit")
    original_results = report.get("physical_evidence")
    if not isinstance(original_results, dict):
        raise PhysicalEvidenceError("Missing original paired physical evidence")
    for label in ("baseline", "candidate"):
        result = original_results.get(label)
        if not isinstance(result, dict):
            raise PhysicalEvidenceError(f"Missing original {label} result")
        origin = result.get("reproducibility")
        if not isinstance(origin, dict):
            raise PhysicalEvidenceError(f"Missing original {label} provenance")
        for name, field, expected in (
            ("run ID", "github_actions_run_id", report["run_id"]),
            ("repo commit", "github_actions_commit_sha", report["repo_commit"]),
            ("image", "openroad_container_image", pins["container"]["image"]),
        ):
            _match(origin.get(field), expected, f"{label} {name}")
    if profile == COMBINATIONAL_IO:
        receipt = _read_dict(root / "physical-evidence" / "cts-compat.json")
        _match(receipt.get("profile"), profile, "CTS receipt profile")
        _match(receipt.get("adapter_sha256"), hashes["cts_adapter"], "CTS adapter SHA")
        staged_cts = root / "physical-evidence" / "cts-stage.tcl"
        if staged_cts.is_symlink() or not staged_cts.is_file():
            raise PhysicalEvidenceError("Missing staged combinational CTS script")
        _match(sha256_file(staged_cts), receipt.get("result_sha256"), "Staged CTS script")
        text = staged_cts.read_text(encoding="utf-8")
        if text.count(REPLACEMENT) != 1:
            raise PhysicalEvidenceError("Missing expected combinational CTS guard")
        restored = text.replace(REPLACEMENT, ORIGINAL).encode("utf-8")
        _match(git_blob_sha(restored), PINNED_CTS_BLOB_SHA, "Pinned CTS source Git blob")
    return manifest, verification


def ingest_paired_ppa(
    request: EvaluationRequest,
    *,
    comparison_path: str | Path,
    artifact_root: str | Path,
    pins_path: str | Path,
    testbench_top: str,
    success_marker: str,
) -> tuple[StageResult, dict[str, MetricResult], PPAComparison | None, tuple[ArtifactRef, ...]]:
    """Recompute every comparable metric against original routed files."""
    root_arg = Path(artifact_root)
    if root_arg.is_symlink():
        raise PhysicalEvidenceError("Physical evidence root must not be a symlink")
    root = root_arg.resolve(strict=True)
    if not root.is_dir():
        raise PhysicalEvidenceError("Physical evidence root must be a directory")
    comparison_arg = Path(comparison_path)
    if comparison_arg.is_symlink():
        raise PhysicalEvidenceError("Physical comparison must not be a symlink")
    comparison_file = comparison_arg.resolve(strict=True)
    if not comparison_file.is_relative_to(root):
        raise PhysicalEvidenceError("Physical comparison must be inside its artifact bundle")
    report = _read_dict(comparison_file)
    pins, hashes, settings = _validate_pins(request, Path(pins_path))
    profile = get_profile(pins)
    required_metrics = metrics_for(profile)
    manifest, _ = _validate_bundle(
        request, report, root, pins, hashes, settings, testbench_top, success_marker
    )
    flow = root / "OpenROAD-flow-scripts" / "flow"
    if not flow.is_dir() or flow.is_symlink():
        raise PhysicalEvidenceError("Complete ORFS result directories are required")
    names = manifest.get("design_nicknames")
    if names != {key: f"{pins['design']['id']}_{key}" for key in ("baseline", "candidate")}:
        raise PhysicalEvidenceError("Unexpected ORFS design nicknames")
    parsed = {}
    originals = report.get("physical_evidence")
    if not isinstance(originals, dict):
        raise PhysicalEvidenceError("Missing original physical evidence")
    for label in ("baseline", "candidate"):
        item = parse_openroad_artifact(
            flow,
            top_module=request.design_context.top_module,
            design_nickname=names[label],
            platform=pins["physical"]["platform"],
            flow_variant=pins["physical"]["flow_variant"],
            physical_profile=profile,
        )
        for key, current in item["physical_ppa"]["evidence"].items():
            path = Path(current["path"])
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                raise PhysicalEvidenceError(f"Unsafe physical artifact: {key}")
            try:
                stored = originals[label]["physical_ppa"]["evidence"][key]["sha256"]
            except (KeyError, TypeError) as exc:
                raise PhysicalEvidenceError(
                    f"Missing original artifact hash: {label} {key}"
                ) from exc
            _match(current["sha256"], stored, f"{label} {key} SHA-256")
        _match(
            item["physical_ppa"]["status"],
            originals[label]["physical_ppa"]["status"],
            f"{label} physical status",
        )
        _match(
            item["physical_ppa"].get("physical_profile", "single_clock"),
            profile,
            f"{label} physical profile",
        )
        _equal_numeric(
            item["physical_ppa"]["clock_period_ns"],
            pins["physical"]["clock_period_ns"],
            f"{label} clock",
        )
        _match(item["power"]["activity_annotated"], False, f"{label} activity policy")
        _match(item["power"]["status"], "ESTIMATED", f"{label} power basis")
        parsed[label] = item

    refs = [
        artifact_ref(comparison_file),
        artifact_ref(root / "physical-evidence" / "inputs.json"),
        artifact_ref(root / "physical-evidence" / "verification" / "verification.json"),
    ]
    if profile == COMBINATIONAL_IO:
        refs.extend(
            (
                artifact_ref(root / "physical-evidence" / "cts-compat.json"),
                artifact_ref(root / "physical-evidence" / "cts-stage.tcl"),
            )
        )
    for label in ("baseline", "candidate"):
        for item in parsed[label]["physical_ppa"]["evidence"].values():
            refs.append(artifact_ref(item["path"]))
    if any(parsed[label]["physical_ppa"]["status"] != "PASS" for label in parsed):
        _match(report.get("status"), "FAIL", "paired physical status")
        failed_metrics = report.get("metrics")
        if not isinstance(failed_metrics, dict) or any(
            isinstance(item, dict) and item.get("status") == "COMPARABLE"
            for item in failed_metrics.values()
        ):
            raise PhysicalEvidenceError("Failing physical run incorrectly claimed comparable PPA")
        return (
            StageResult(
                status="FAIL",
                tool="OpenROAD",
                artifacts=tuple(refs),
                reason="Physical implementation failed timing, DRC, antenna, or final LEC",
            ),
            {},
            None,
            tuple(refs),
        )
    _match(report.get("status"), "PASS", "paired physical status")
    source_metrics = report.get("metrics")
    if not isinstance(source_metrics, dict) or set(source_metrics) != set(required_metrics):
        raise PhysicalEvidenceError("Paired metric list is incomplete or unexpected")
    comparisons = {}
    candidate_metrics = {}
    for key, (unit, endpoint, method) in required_metrics.items():
        item = source_metrics[key]
        if not isinstance(item, dict):
            raise PhysicalEvidenceError(f"Missing physical metric: {key}")
        for field, value in (
            ("status", "COMPARABLE"),
            ("unit", unit),
            ("endpoint", endpoint),
            ("method", method),
            ("settings_sha256", settings),
        ):
            _match(item.get(field), value, f"{key} {field}")

        def parsed_value(label: str) -> float:
            values = parsed[label]
            if key == "estimated_power_mw":
                return _number(values["power"]["power_mw"], f"{label} {key}")
            return _number(values["physical_ppa"][key], f"{label} {key}")

        before, after = parsed_value("baseline"), parsed_value("candidate")
        change = after - before
        relative = 100 * change / before if before else None
        for name, claimed, measured in (
            ("baseline", item.get("baseline"), before),
            ("candidate", item.get("candidate"), after),
            ("absolute_change", item.get("absolute_change"), change),
        ):
            _equal_numeric(claimed, measured, f"{key} {name}")
        if relative is None:
            _match(item.get("relative_change_pct"), None, f"{key} relative")
        else:
            _equal_numeric(item.get("relative_change_pct"), relative, f"{key} relative")

        def evidence(label: str) -> ArtifactRef:
            raw = parsed[label]["physical_ppa"]["evidence"]["final_metrics"]
            return artifact_ref(raw["path"])

        baseline_metric = MetricResult(
            status="MEASURED",
            value=before,
            unit=unit,
            endpoint=endpoint,
            method=method,
            settings_sha256=settings,
            evidence=evidence("baseline"),
        )
        candidate_metric = MetricResult(
            status="MEASURED",
            value=after,
            unit=unit,
            endpoint=endpoint,
            method=method,
            settings_sha256=settings,
            evidence=evidence("candidate"),
        )
        comparisons[key] = MetricComparison(
            status="COMPARABLE",
            baseline=baseline_metric,
            candidate=candidate_metric,
            absolute_change=change,
            relative_change_pct=relative,
        )
        public_name = "power_mw" if key == "estimated_power_mw" else key
        candidate_metrics[public_name] = candidate_metric
    energy = report.get("energy")
    if not isinstance(energy, dict):
        raise PhysicalEvidenceError("Missing energy status")
    _match(energy.get("status"), "NOT_MEASURED", "energy status")
    return (
        StageResult(
            status="PASS",
            tool="OpenROAD",
            artifacts=tuple(refs),
            reason=(
                "Paired combinational virtual-I/O PPA verified; no Fmax/hold reported"
                if profile == COMBINATIONAL_IO
                else "Paired physical PPA verified; power uses default activity, energy unmeasured"
            ),
        ),
        candidate_metrics,
        PPAComparison(metrics=comparisons),
        tuple(refs),
    )
