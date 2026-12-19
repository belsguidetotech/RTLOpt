"""Fail-closed provenance and simulation contract for the original RTLLM pilot."""

import hashlib
import json
from pathlib import Path

MANIFEST = "design_native_pilot_v1.toml"
LOCK = "datasets/rtllm_native_pilot_v1/source-lock.json"
LOCK_SHA256 = "9d3cfe648a4891729d55ad02cbcc3960329d2b0fb7314b6d0045dbeeb0e7f359"
ROOT = Path(__file__).resolve().parents[1]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ordinary_file(root: Path, relative: str) -> Path:
    name = Path(relative)
    path = root / name
    if (
        name.is_absolute()
        or ".." in name.parts
        or path.resolve(strict=True) != path
        or not path.is_file()
        or not path.is_relative_to(root)
    ):
        raise ValueError(f"Unsafe pilot path: {relative}")
    return path


def read_lock(root: Path = ROOT) -> dict:
    data = ordinary_file(root, LOCK).read_bytes()
    if sha256(data) != LOCK_SHA256:
        raise ValueError("Native pilot lock differs from reviewed provenance")
    return json.loads(data)


def verify_original(data: bytes, asset: dict) -> None:
    blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if len(data) != asset["size"] or sha256(data) != asset["sha256"] or blob != asset["git_blob"]:
        raise ValueError(f"Original source differs from pinned upstream: {asset['path']}")


def validate_pilot(
    manifest: Path,
    *,
    testbench_top: str | None = None,
    success_marker: str | None = None,
    pins: Path | None = None,
    root: Path = ROOT,
) -> dict | None:
    """Check reviewed inputs, not the candidate RTL replacing the golden path."""
    if manifest.name != MANIFEST:
        from rtlbaseline.native_expansion import validate_expansion

        return validate_expansion(
            manifest,
            testbench_top=testbench_top,
            success_marker=success_marker,
            pins=pins,
            root=root,
        )
    lock = read_lock(root)
    matches = [row for row in lock["designs"] if root / row["manifest"] == manifest]
    if len(matches) != 1:
        raise ValueError("Unregistered native pilot manifest")
    row = matches[0]
    for relative, expected in row["frozen"].items():
        if sha256(ordinary_file(root, relative).read_bytes()) != expected:
            raise ValueError(f"Frozen pilot input changed: {relative}")
    for asset in row["originals"].values():
        path = row["base"] + "/" + Path(asset["path"]).name
        verify_original(ordinary_file(root, path).read_bytes(), asset)
    if testbench_top is not None and testbench_top != row["testbench_top"]:
        raise ValueError("Native pilot testbench top differs from the reviewed oracle")
    if success_marker is not None and success_marker != row["success_marker"]:
        raise ValueError("Native pilot success marker differs from the reviewed oracle")
    if pins is not None and pins != root / row["pins"]:
        raise ValueError("Native pilot physical pins differ from the reviewed scenario")
    return {
        "protocol": lock["protocol"],
        "revision": lock["revision"],
        "lock_sha256": LOCK_SHA256,
        "originals": row["originals"],
        "failure_markers": lock["failure_markers"],
        "physical_constraints_origin": row["physical_constraints_origin"],
        "physical_caveat": row["physical_caveat"],
    }
