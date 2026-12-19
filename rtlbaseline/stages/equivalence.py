"""Formal equivalence checking for reference and candidate RTL."""

import json
import shutil
import time
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Sequence

from rtlbaseline.backends.base import get_tool_version, run_tool, sha256_file
from rtlbaseline.config import DesignConfig
from rtlbaseline.sv_bundle import elaborate


def _yosys_path(path: Path, *, strict: bool = True) -> str:
    """Quote file paths for Yosys commands inside an EQY configuration."""
    value = str(path.resolve(strict=strict))

    if any(char in value for char in ("\n", "\r", '"')):
        raise ValueError(f"Unsupported character in RTL path: {value}")

    return f'"{value}"'


def _elaborate_interfaces(
    top: str,
    gold_sources: str,
    gate_sources: str,
    root: Path,
    timeout: float,
    *,
    reader: str = "read_verilog -sv",
) -> tuple[str, dict]:
    """Confirm the external contract before EQY selects matching partitions."""
    script = root / "interfaces.ys"
    gold_json, gate_json = (root / name for name in ("gold.json", "gate.json"))
    lines = []
    for sources, destination in ((gold_sources, gold_json), (gate_sources, gate_json)):
        lines.extend(
            (
                f"{reader} {sources}",
                f"prep -top {top}",
                "check -assert",
                f"write_json {_yosys_path(destination, strict=False)}",
                "design -reset",
            )
        )
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    execution = run_tool(
        ["yosys", "-s", str(script)],
        cwd=root,
        log_dir=root,
        name="interface_validation",
        timeout=timeout,
    )
    evidence = {
        "script": {"path": str(script), "sha256": sha256_file(script)},
        "execution": execution.to_dict(),
    }
    if execution.status != "PASS":
        return ("TIMEOUT" if execution.status == "TIMEOUT" else "ERROR"), evidence

    def signature(path: Path):
        module = json.loads(path.read_bytes())["modules"][top]
        ports = [
            (
                name,
                port["direction"],
                len(port["bits"]),
                port.get("signed", 0),
                port.get("offset", 0),
                port.get("upto", 0),
            )
            for name, port in module["ports"].items()
        ]
        return ports, module.get("parameter_default_values", {})

    evidence.update(
        golden=signature(gold_json),
        candidate=signature(gate_json),
    )
    return ("PASS" if evidence["golden"] == evidence["candidate"] else "FAIL"), evidence


def _diagnostic_trace(proof_dir: Path) -> dict | None:
    """Retain one deterministic EQY VCD diagnostic; do not reinterpret proof status."""
    strategies = proof_dir / "strategies"
    if strategies.is_symlink() or not strategies.is_dir():
        return None
    for path in sorted(strategies.rglob("trace*.vcd")):
        if (
            path.is_file()
            and not path.is_symlink()
            and path.resolve() == path.absolute()
            and path.stat().st_size > 0
        ):
            return {"path": str(path), "sha256": sha256_file(path)}
    return None


def check_equivalence(
    config: DesignConfig,
    *,
    candidate_files: Sequence[str | Path],
    log_dir: str | Path,
    timeout: float = 300,
    depth: int = 12,
) -> dict:
    """Check candidate RTL against the immutable reference design.

    Both designs must expose the same top-module name and interface.
    NOT_PROVEN can indicate a mismatch or an inconclusive proof.
    """
    if isinstance(candidate_files, (str, Path)) or not candidate_files:
        raise ValueError("candidate_files must be a nonempty sequence of paths")

    if not (1 <= depth <= 100):
        raise ValueError("depth must be between 1 and 100")

    started = time.monotonic()
    reference = tuple(Path(path).resolve(strict=True) for path in config.rtl_files)
    candidates = tuple(Path(path).resolve(strict=True) for path in candidate_files)

    reference_hashes = [sha256_file(path) for path in reference]
    candidate_hashes = [sha256_file(path) for path in candidates]

    output_root = Path(log_dir).resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    result = {
        "status": "NOT_RUN",
        "tool": "eqy",
        "top_module": config.top_module,
        "sanity_check_identical_files": (reference_hashes == candidate_hashes),
        "reference": [
            {"path": str(path), "sha256": digest}
            for path, digest in zip(reference, reference_hashes, strict=True)
        ],
        "candidate": [
            {"path": str(path), "sha256": digest}
            for path, digest in zip(candidates, candidate_hashes, strict=True)
        ],
        "execution": None,
        "configuration": None,
        "proof_status": None,
        "eqy_output_directory": None,
        "counterexample": None,
        "interface_validation": None,
        "reason": None,
    }

    if shutil.which("eqy") is None:
        result["status"] = "UNAVAILABLE"
        result["reason"] = "EQY executable not found"
        return result

    run_dir = output_root / f"equivalence_{uuid.uuid4().hex[:12]}"
    run_dir.mkdir(parents=True, exist_ok=False)

    config_file = run_dir / "comparison.eqy"

    gold_sources = " ".join(_yosys_path(path) for path in reference)
    gate_sources = " ".join(_yosys_path(path) for path in candidates)
    reader = "read_verilog -sv"
    if config.bundle is not None:
        gold_il, gold_report = elaborate(config, run_dir, timeout)
        result["golden_elaboration"] = gold_report
        remaining = timeout - (time.monotonic() - started)
        if gold_report["status"] != "PASS" or remaining <= 0:
            result.update(
                status="TIMEOUT" if remaining <= 0 else gold_report["status"],
                execution=gold_report["execution"],
                reason="Golden bundle elaboration failed",
            )
            return result
        gate_il, gate_report = elaborate(replace(config, rtl_files=candidates), run_dir, remaining)
        result["candidate_elaboration"] = gate_report
        if gate_report["status"] != "PASS":
            result.update(
                status=gate_report["status"],
                execution=gate_report["execution"],
                reason="Candidate bundle elaboration failed",
            )
            return result
        gold_sources, gate_sources = _yosys_path(gold_il), _yosys_path(gate_il)
        reader = "read_rtlil"
    remaining = timeout - (time.monotonic() - started)
    if remaining <= 0:
        result.update(
            status="TIMEOUT", reason="Formal budget exhausted before interface validation"
        )
        return result
    interface_status, evidence = _elaborate_interfaces(
        config.top_module,
        gold_sources,
        gate_sources,
        run_dir,
        remaining,
        **({"reader": reader} if config.bundle else {}),
    )
    result["interface_validation"] = evidence
    if interface_status != "PASS":
        result["status"] = interface_status
        result["execution"] = evidence["execution"]
        result["reason"] = (
            "Candidate top-level interface or parameter defaults differ from the reference"
            if interface_status == "FAIL"
            else "Yosys could not elaborate both top-level interfaces"
        )
        return result
    remaining = timeout - (time.monotonic() - started)
    if remaining <= 0:
        result["status"] = "TIMEOUT"
        result["reason"] = "Formal budget exhausted during interface validation"
        return result

    eqy_config = "\n".join(
        [
            "[gold]",
            f"{reader} {gold_sources}",
            f"prep -top {config.top_module}",
            "",
            "[gate]",
            f"{reader} {gate_sources}",
            f"prep -top {config.top_module}",
            "",
            "[strategy induction]",
            "use sat",
            f"depth {depth}",
            "",
        ]
    )

    config_file.write_text(eqy_config, encoding="utf-8")

    proof_dir = run_dir / "proof"

    execution = run_tool(
        ["eqy", "-d", str(proof_dir), str(config_file)],
        cwd=run_dir,
        log_dir=run_dir,
        name="eqy_equivalence",
        timeout=remaining,
    )

    pass_marker = proof_dir / "PASS"
    fail_marker = proof_dir / "FAIL"

    proof_passed = execution.status == "PASS" and pass_marker.is_file() and not fail_marker.exists()

    if proof_passed:
        status = "PASS"
        reason = None

    elif execution.status == "TIMEOUT":
        status = "TIMEOUT"
        reason = execution.error or "EQY execution timed out"

    elif execution.status == "ERROR":
        status = "ERROR"
        reason = execution.error or "EQY execution failed"

    elif fail_marker.is_file() and not pass_marker.exists():
        status = "NOT_PROVEN"
        reason = (
            "EQY did not establish equivalence. Inspect proof partitions and counterexample traces."
        )

    else:
        status = "ERROR"
        reason = "EQY did not produce a consistent proof result. Inspect the EQY execution log."

    result["tool_version"] = get_tool_version(["eqy", "--version"], cwd=run_dir)
    result["status"] = status
    result["reason"] = reason
    result["execution"] = execution.to_dict()

    proof_status_file = (
        pass_marker if proof_passed else fail_marker if fail_marker.is_file() else None
    )

    result["proof_status"] = (
        {
            "path": str(proof_status_file),
            "sha256": sha256_file(proof_status_file),
        }
        if proof_status_file is not None
        else None
    )

    result["eqy_output_directory"] = str(proof_dir)
    if status == "NOT_PROVEN":
        result["counterexample"] = _diagnostic_trace(proof_dir)

    result["configuration"] = {
        "path": str(config_file),
        "sha256": sha256_file(config_file),
        "depth": depth,
        "yosys_version": get_tool_version(
            ["yosys", "-V"],
            cwd=run_dir,
        ),
    }

    return result
