"""Formal equivalence checking for reference and candidate RTL."""

import re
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
        "reason": None,
    }

    if shutil.which("eqy") is None:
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

    execution = run_tool(
        ["eqy", str(config_file)],
        cwd=run_dir,
        log_dir=run_dir,
        name="eqy_equivalence",
        timeout=timeout,
    )

    log = Path(execution.log_file).read_text(
        encoding="utf-8",
        errors="replace",
    )

    proved = execution.status == "PASS" and bool(
        re.search(
            r"Successfully proved designs equivalent"
            r"|DONE\s*\(PASS,\s*rc=0\)",
            log,
        )
    )

    result["status"] = (
        "PASS"
        if proved
        else ("NOT_PROVEN" if execution.status in {"PASS", "FAIL"} else execution.status)
    )

    result["reason"] = None if proved else "See EQY log for a mismatch or inconclusive proof"

    result["execution"] = execution.to_dict()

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
