"""Purely local RTL-OPT inventory tests."""

import subprocess
from pathlib import Path

import pytest

from research.inventory_rtlopt import InventoryError, inspect_rtlopt


def _run(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _repo(tmp_path: Path) -> Path:
    _run(tmp_path, "init", "-q")
    _run(tmp_path, "config", "user.name", "Harness Test")
    _run(tmp_path, "config", "user.email", "test@example.org")
    (tmp_path / "LICENSE").write_text("MIT", encoding="utf-8")
    for name in ("adder", "adder_ref", "alu", "alu_ref"):
        folder = tmp_path / "benchmark" / name
        folder.mkdir(parents=True)
        (folder / f"{name}.v").write_text("module m; endmodule\n", encoding="utf-8")
    _run(tmp_path, "add", "LICENSE", "benchmark")
    _run(tmp_path, "commit", "-qm", "fixture")
    return tmp_path


def test_real_git_snapshot_inventory(tmp_path):
    root = _repo(tmp_path)
    doc = inspect_rtlopt(root)
    assert doc["design_count"] == 2
    assert doc["pairs_found"] == 2
    assert len(doc["upstream_git_revision"]) == 40
    assert doc["designs"][0]["formal_equivalence"] == "NOT_RUN"
    assert doc["designs"][0]["physical_ppa"] == "NOT_RUN"


def test_dirty_dataset_rejected(tmp_path):
    root = _repo(tmp_path)
    (root / "benchmark" / "adder" / "adder.v").write_text("new RTL\n", encoding="utf-8")
    with pytest.raises(InventoryError, match="dirty"):
        inspect_rtlopt(root)


def test_missing_pair_not_construed_as_valid(tmp_path):
    root = _repo(tmp_path)
    _run(root, "rm", "-rq", "benchmark/adder_ref")
    _run(root, "commit", "-qm", "remove ref")
    doc = inspect_rtlopt(root)
    assert doc["pairs_found"] == 1
    assert any(x["status"] == "INCOMPLETE_PAIR" for x in doc["designs"])
