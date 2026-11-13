"""Formal equivalence checking for reference and candidate RTL."""

import shutil
import uuid
from pathlib import Path
from typing import Sequence

from rtlbaseline.backends.base import get_tool_version, run_tool, sha256_file
from rtlbaseline.config import DesignConfig


def _yosys_path(path: Path) -> str:
    """Quote file paths for Yosys commands inside an EQY configuration."""
    value = str(path.resolve(strict=True))

    if any(char in value for char in ("\n", "\r", '"')):
        raise ValueError(f"Unsupported character in RTL path: {value}")

    return f'"{value}"'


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

    eqy_config = "\n".join(
        [
            "[gold]",
            f"read_verilog -sv {gold_sources}",
            f"prep -top {config.top_module}",
            "",
            "[gate]",
            f"read_verilog -sv {gate_sources}",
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
        timeout=timeout,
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
