"""Frozen original-source admission contract for the RTLLM/Secworks expansion."""

import hashlib
import json
import re
from pathlib import Path

EXPANSION_MANIFEST = "design_native_expansion_v1.toml"
EXPANSION_LOCK = "datasets/rtlrecipe_v1/source-lock.json"
EXPANSION_LOCK_SHA256 = "724adcbad5cc0bd3846271a4dbc22139a90bea1d443158f63c45b1e1b4c63812"
ROOT = Path(__file__).resolve().parents[1]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_at(root: Path, name: str) -> Path:
    rel = Path(name)
    path = root / rel
    if rel.is_absolute() or ".." in rel.parts or path.resolve(strict=True) != path:
        raise ValueError(f"Unsafe expansion path: {name}")
    if not path.is_file() or not path.is_relative_to(root):
        raise ValueError(f"Missing expansion file: {name}")
    return path


def read_expansion(root: Path = ROOT) -> dict:
    data = file_at(root, EXPANSION_LOCK).read_bytes()
    if digest(data) != EXPANSION_LOCK_SHA256:
        raise ValueError("Expansion original-source lock changed")
    lock = json.loads(data)
    verify_asset(file_at(root, "datasets/rtlrecipe_v1/RTLLM-LICENSE"), lock["rtllm_license"])
    return lock


def verify_asset(path: Path, asset: dict) -> None:
    data = path.read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if (len(data), digest(data), blob) != (asset["size"], asset["sha256"], asset["git_blob"]):
        raise ValueError(f"Original upstream bytes changed: {path}")


def validate_row(root: Path, row: dict) -> None:
    for name, sha in row["frozen"].items():
        if digest(file_at(root, name).read_bytes()) != sha:
            raise ValueError(f"Frozen expansion input changed: {name}")
    for name, asset in row["originals"].items():
        verify_asset(file_at(root, f"{row['base']}/{name}"), asset)


def expansion_row(manifest: Path, root: Path = ROOT) -> dict | None:
    if manifest.name != EXPANSION_MANIFEST:
        return None
    rows = [
        row
        for row in read_expansion(root)["designs"]
        if row.get("manifest") and root / row["manifest"] == manifest
    ]
    if len(rows) != 1:
        raise ValueError("Unregistered expansion manifest")
    return rows[0]


def validate_expansion(
    manifest: Path, *, testbench_top=None, success_marker=None, pins=None, root: Path = ROOT
) -> dict | None:
    row = expansion_row(manifest, root)
    if row is None:
        return None
    validate_row(root, row)
    if row["native_status"] != "BASELINE_NATIVE_PASS":
        raise ValueError("Expansion native qualification failed")
    if testbench_top is not None and row["testbench_top"] != testbench_top:
        raise ValueError("Expansion testbench top differs from the frozen oracle")
    if success_marker is not None and row["success_marker"] != success_marker:
        raise ValueError("Expansion success marker differs from the frozen oracle")
    if pins is not None and (
        row["admission"] != "READY_IDENTITY_ATTEMPT" or pins != root / row["pins"]
    ):
        raise ValueError("Expansion physical scenario is held or pins differ")
    return {
        "protocol": "rtlrecipe-native-expansion-v1",
        "revision": row["revision"],
        "lock_sha256": EXPANSION_LOCK_SHA256,
        "originals": row["originals"],
        "failure_markers": row["failure_markers"],
        "runtime_data": row["runtime_data"],
        "expected_native_case_count": row["expected_native_case_count"],
        "physical_constraints_origin": "RTLRecipe experiment scenario; not upstream",
        "physical_caveat": row["physical_caveat"],
    }


def native_case_count_ok(output: str, expected: int | None) -> bool:
    if expected is None:
        return True
    counts = re.findall(
        r"^\s*\*\*\* All\s+(\d+)\s+test cases completed successfully\.?\s*$",
        output,
        re.M,
    )
    return len(counts) == 1 and int(counts[0]) == expected
