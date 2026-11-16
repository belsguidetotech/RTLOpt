"""Fail-closed RTL-OPT onboarding with a clean artificial upstream Git snapshot."""

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from research.inventory_rtlopt import inspect_rtlopt
from research.onboard_rtlopt import OnboardingError, probe


def fixture_repo(tmp_path: Path, *, wrong_expert=False) -> tuple[Path, Path]:
    root = tmp_path / "rtlopt"
    (root / "benchmark" / "adder").mkdir(parents=True)
    (root / "benchmark" / "adder_ref").mkdir(parents=True)
    (root / "LICENSE").write_text("MIT test license\n")
    (root / "benchmark" / "adder" / "adder.v").write_text(
        "module adder(input a, b, output y); assign y=a^b; endmodule\n"
    )
    (root / "benchmark" / "adder_ref" / "adder_ref.v").write_text(
        "module adder_ref(input a, b, output y); assign y=a&b; endmodule\n"
        if wrong_expert
        else "module adder_ref(input a, b, output y); assign y=a^b; endmodule\n"
    )
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.email=t@example.test",
            "-c",
            "user.name=Test",
            "commit",
            "-qm",
            "fixed",
        ],
        check=True,
    )
    inv = inspect_rtlopt(root)
    inv_path = tmp_path / "inventory.json"
    inv_path.write_text(json.dumps(inv))
    return root, inv_path


def test_preview_only_preserves_original_hashes(tmp_path):
    root, inv = fixture_repo(tmp_path)
    result = probe(
        dataset_root=root, inventory_file=inv, design="adder", output_dir=tmp_path / "probe"
    )
    assert result["status"] == "STAGED_NOT_PROVEN"
    receipt = json.loads((tmp_path / "probe" / "onboarding.json").read_text())
    assert receipt["expert"]["top"] == "adder_ref"
    assert "module adder(" in (tmp_path / "probe" / "expert_normalized.v").read_text()
    assert receipt["physical_ppa"].startswith("BLOCKED_")
    with pytest.raises(OnboardingError, match="already exists"):
        probe(dataset_root=root, inventory_file=inv, design="adder", output_dir=tmp_path / "probe")


def test_formal_pass_is_not_physical_pass(tmp_path):
    root, inv = fixture_repo(tmp_path)
    with (
        patch("research.onboard_rtlopt.compile_rtl", return_value={"status": "PASS"}),
        patch("research.onboard_rtlopt.check_equivalence", return_value={"status": "PASS"}),
    ):
        result = probe(
            dataset_root=root,
            inventory_file=inv,
            design="adder",
            output_dir=tmp_path / "probe",
            execute_formal=True,
        )
    assert result["status"] == "FORMAL_PROVED_PHYSICAL_BLOCKED"
    assert result["formal"] == "PROVED"
    assert "BLOCKED" in result["physical"]


def test_inconclusive_formal_fails_closed(tmp_path):
    root, inv = fixture_repo(tmp_path)
    with (
        patch("research.onboard_rtlopt.compile_rtl", return_value={"status": "PASS"}),
        patch("research.onboard_rtlopt.check_equivalence", return_value={"status": "NOT_PROVEN"}),
    ):
        result = probe(
            dataset_root=root,
            inventory_file=inv,
            design="adder",
            output_dir=tmp_path / "probe",
            execute_formal=True,
        )
    assert result["status"] == "FORMAL_NOT_PROVEN"


def test_dirty_dataset_refused(tmp_path):
    root, inv = fixture_repo(tmp_path)
    (root / "benchmark" / "adder" / "adder.v").write_text("module adder; endmodule\n")
    with pytest.raises(OnboardingError, match="dirty"):
        probe(dataset_root=root, inventory_file=inv, design="adder", output_dir=tmp_path / "probe")


def test_unpinned_inventory_refused(tmp_path):
    root, inv = fixture_repo(tmp_path)
    data = json.loads(inv.read_text())
    data["upstream_git_revision"] = "0" * 40
    inv.write_text(json.dumps(data))
    with pytest.raises(OnboardingError, match="revision"):
        probe(dataset_root=root, inventory_file=inv, design="adder", output_dir=tmp_path / "probe")


def test_multiple_module_expert_refused(tmp_path):
    root, inv = fixture_repo(tmp_path)
    p = root / "benchmark" / "adder_ref" / "adder_ref.v"
    p.write_text(p.read_text() + "module extra; endmodule\n")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.email=t@example.test",
            "-c",
            "user.name=Test",
            "commit",
            "-qm",
            "update",
        ],
        check=True,
    )
    inv.write_text(json.dumps(inspect_rtlopt(root)))
    with pytest.raises(OnboardingError, match="single-module"):
        probe(dataset_root=root, inventory_file=inv, design="adder", output_dir=tmp_path / "probe")
