"""Fail-closed baseline preparation for the existing Academy campaign entrypoint.

This module does not dispatch models, select candidates, or implement physical
PPA. It makes one-time baseline preparation a resumable campaign prerequisite.
"""

import fcntl
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _digest(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected regular evidence file: {path}")
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _inventory(root: Path) -> dict[str, str]:
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink in reference evidence: {path}")
        if path.is_file() and path != root / "reference_receipt.json":
            files[str(path.relative_to(root))] = _digest(path)
    return files


def prepare_reference(
    output: Path,
    *,
    identity: Callable[[], dict[str, Any]],
    measure: Callable[[Path], Path],
    validate: Callable[[Path], None],
) -> Path:
    """Prepare once, or reuse an unchanged complete reference. Never overwrite it.

    An incomplete reference fails closed. The operator may start a new campaign
    directory after investigating, without overwriting partial evidence.
    """
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    root = output / "reference"
    receipt = root / "reference_receipt.json"
    report = root / "baseline_report.json"
    lock_path = output / ".reference.lock"
    if lock_path.is_symlink():
        raise ValueError("Reference lock must not be a symlink")
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        expected = identity()
        if root.is_symlink():
            raise ValueError("Reference directory must not be a symlink")
        if root.exists():
            _digest(receipt)
            previous = json.loads(receipt.read_bytes())
            if previous != {
                "schema": "rtlrecipe.reference.v1",
                "identity": expected,
                "artifacts": _inventory(root),
            }:
                raise ValueError("Reference evidence or frozen settings changed")
            validate(report)
            return report
        if any(path != lock_path for path in output.iterdir()):
            raise ValueError("Auto-baseline requires a new output or its original reference")
        root.mkdir(exist_ok=False)
        actual = measure(root)
        if actual.resolve(strict=True) != report or report.is_symlink():
            raise ValueError("Baseline runner returned an unexpected report path")
        validate(report)
        if identity() != expected:
            raise ValueError("Frozen reference inputs changed during measurement")
        payload = {
            "schema": "rtlrecipe.reference.v1",
            "identity": expected,
            "artifacts": _inventory(root),
        }
        with receipt.open("x", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
        return report
