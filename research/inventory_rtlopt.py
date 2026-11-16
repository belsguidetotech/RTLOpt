"""Read-only local RTL-OPT inventory; never claims functional or physical readiness.

Clone hkust-zhiyao/RTL-OPT to a dedicated read-only directory before running.
Pairs suboptimal design directories with *_ref expert RTL directories, records
file hashes and upstream Git SHA, but does NOT treat references as proofs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any


class InventoryError(ValueError):
    """Unusable or unpinned external dataset snapshot."""


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise InventoryError("Could not validate RTL-OPT upstream Git snapshot") from exc


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rtl_files(root: Path, source: Path) -> list[dict[str, str]]:
    files = []
    for f in sorted(source.rglob("*.v")):
        if f.is_symlink() or not f.is_file() or not f.resolve().is_relative_to(root):
            raise InventoryError(f"Unsafe dataset RTL input: {f}")
        files.append({"path": str(f.relative_to(root)), "sha256": _hash(f)})
    return files


def inspect_rtlopt(dataset_root: Path) -> dict[str, Any]:
    root = dataset_root.resolve(strict=True)
    benchmark = root / "benchmark"
    license_file = root / "LICENSE"
    if not benchmark.is_dir() or not license_file.is_file():
        raise InventoryError("Not an RTL-OPT checkout with benchmark/ and LICENSE")
    if _git(root, "status", "--porcelain", "--untracked-files=normal"):
        raise InventoryError("RTL-OPT checkout is dirty; use a clean pinned revision")
    revision = _git(root, "rev-parse", "HEAD")
    if len(revision) != 40:
        raise InventoryError("Expected full upstream Git SHA")
    names = sorted(x for x in benchmark.iterdir() if x.is_dir() and not x.name.endswith("_ref"))
    rows = []
    for src in names:
        ref = benchmark / f"{src.name}_ref"
        source_files = _rtl_files(root, src)
        reference_files = _rtl_files(root, ref) if ref.is_dir() else []
        rows.append(
            {
                "design": src.name,
                "suboptimal_rtl": source_files,
                "expert_reference_rtl": reference_files,
                "status": (
                    "PAIR_FOUND_NOT_VALIDATED"
                    if source_files and reference_files
                    else "INCOMPLETE_PAIR"
                ),
                "formal_equivalence": "NOT_RUN",
                "physical_ppa": "NOT_RUN",
                "requires": [
                    "per-design top and interface validation",
                    "testbench and formal proof setup",
                    "physical constraints, Liberty, and per-design ORFS adapter",
                ],
            }
        )
    return {
        "schema_version": "1.0",
        "dataset": "RTL-OPT",
        "upstream_repository": "https://github.com/hkust-zhiyao/RTL-OPT",
        "upstream_git_revision": revision,
        "license_sha256": _hash(license_file),
        "design_count": len(rows),
        "pairs_found": sum(x["status"] == "PAIR_FOUND_NOT_VALIDATED" for x in rows),
        "designs": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = inspect_rtlopt(args.dataset_root)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(result, out, indent=2, sort_keys=True)
            out.write("\n")
    except (InventoryError, FileNotFoundError, OSError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "status": "INVENTORIED_NOT_EVALUATED",
                "designs": result["design_count"],
                "pairs_found": result["pairs_found"],
                "upstream_git_revision": result["upstream_git_revision"],
                "output": str(args.output),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
