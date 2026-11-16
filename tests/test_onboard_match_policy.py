"""A new formal proof may override an internal-cutpoint FAIL, never an actual output FAIL."""

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from research.inventory_rtlopt import inspect_rtlopt
from research.onboard_rtlopt import (
    OnboardingError,
    _load_match_policy,
    _retry_with_match_policy,
    probe,
)


def make_repo(tmp_path: Path) -> tuple[Path, Path, Path]:
    repo = tmp_path / "data"
    (repo / "benchmark/adder").mkdir(parents=True)
    (repo / "benchmark/adder_ref").mkdir(parents=True)
    (repo / "LICENSE").write_text("test\n")
    (repo / "benchmark/adder/adder.v").write_text(
        "module adder(input a, output reg y); always @* y = a; endmodule\n"
    )
    (repo / "benchmark/adder_ref/adder_ref.v").write_text(
        "module adder_ref(input a, output reg y); always @* y = a; endmodule\n"
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=t@test.test",
            "-c",
            "user.name=Test",
            "commit",
            "-qm",
            "pin",
        ],
        check=True,
    )
    inv = tmp_path / "inventory.json"
    inv.write_text(json.dumps(inspect_rtlopt(repo)))
    rev = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    pol = tmp_path / "match.json"
    pol.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "dataset": "RTL-OPT",
                "design": "adder",
                "upstream_git_revision": rev,
                "exclude_internal": ["Add_0"],
                "observable_outputs": ["y"],
            }
        )
    )
    return repo, inv, pol


def test_policy_must_pin_revision_and_cannot_hide_output(tmp_path):
    _repo, _inv, pol = make_repo(tmp_path)
    rev = json.loads(pol.read_text())["upstream_git_revision"]
    assert _load_match_policy(pol, "adder", rev)["exclude_internal"] == ["Add_0"]
    data = json.loads(pol.read_text())
    data["exclude_internal"] = ["y"]
    pol.write_text(json.dumps(data))
    with pytest.raises(OnboardingError, match="observable"):
        _load_match_policy(pol, "adder", rev)
    data["exclude_internal"] = ["Add_0"]
    pol.write_text(json.dumps(data))
    with pytest.raises(OnboardingError, match="revision"):
        _load_match_policy(pol, "adder", "f" * 40)


def test_second_proof_preserves_first_failed_report(tmp_path):
    _repo, _inv, _policy = make_repo(tmp_path)
    original_dir = tmp_path / "first" / "proof"
    original_dir.mkdir(parents=True)
    (original_dir.parent / "comparison.eqy").write_text(
        "[gold]\nread_verilog a.v\n[gate]\nread_verilog b.v\n[strategy induction]\nuse sat\n"
    )
    output = tmp_path / "new"
    output.mkdir()

    def fake_run(config, proof, staged, timeout):
        proof.mkdir()
        (proof / "PASS").write_text("passed\n")
        (proof / "matched.ids").write_text("adder y y\n")
        return 0

    with patch("research.onboard_rtlopt.execute_eqy", side_effect=fake_run):
        rec = _retry_with_match_policy(
            formal={"eqy_output_directory": str(original_dir)},
            output=output,
            policy={"exclude_internal": ["Add_0"], "observable_outputs": ["y"]},
            timeout=300,
        )
    assert rec["status"] == "PROVED"
    assert rec["all_observables_matched"] is True
    assert "gold-nomatch Add_0" in (output / "formal_match_policy/comparison.eqy").read_text()
    assert "gate-nomatch Add_0" in (output / "formal_match_policy/comparison.eqy").read_text()
    assert (original_dir.parent / "comparison.eqy").is_file()


def test_missing_observable_cannot_claim_proof(tmp_path):
    original = tmp_path / "old" / "proof"
    original.mkdir(parents=True)
    (original.parent / "comparison.eqy").write_text(
        "[gold]\na\n[gate]\nb\n[strategy induction]\nuse sat\n"
    )
    out = tmp_path / "new"
    out.mkdir()

    def fake(config, proof, staged, timeout):
        proof.mkdir()
        (proof / "PASS").write_text("passed\n")
        (proof / "matched.ids").write_text("adder internal internal\n")
        return 0

    with patch("research.onboard_rtlopt.execute_eqy", side_effect=fake):
        rec = _retry_with_match_policy(
            formal={"eqy_output_directory": str(original)},
            output=out,
            policy={"exclude_internal": ["Add_0"], "observable_outputs": ["y"]},
            timeout=30,
        )
    assert rec["status"] == "NOT_PROVEN"


def test_probe_end_to_end_with_mocked_second_eqy(tmp_path):
    root, inv, pol = make_repo(tmp_path)
    fake = {"status": "NOT_PROVEN", "eqy_output_directory": "fake"}
    with (
        patch("research.onboard_rtlopt.compile_rtl", return_value={"status": "PASS"}),
        patch("research.onboard_rtlopt.check_equivalence", return_value=fake),
        patch(
            "research.onboard_rtlopt._retry_with_match_policy",
            return_value={"status": "PROVED", "config_sha256": "ab"},
        ) as retry,
    ):
        result = probe(
            dataset_root=root,
            inventory_file=inv,
            design="adder",
            output_dir=tmp_path / "out",
            execute_formal=True,
            match_policy=pol,
        )
    assert result["status"] == "FORMAL_PROVED_WITH_MATCH_POLICY_PHYSICAL_BLOCKED"
    saved = json.loads((tmp_path / "out/onboarding.json").read_text())
    assert saved["formal"]["status"] == "NOT_PROVEN"
    assert saved["proof_authority"] == "EQY_REPROVED_WITH_EXPLICIT_MATCH_POLICY"
    assert saved["physical_ppa"].startswith("BLOCKED_")
    retry.assert_called_once()


def test_omitting_a_design_output_is_rejected(tmp_path):
    root, inv, pol = make_repo(tmp_path)
    source = root / "benchmark/adder/adder.v"
    expert = root / "benchmark/adder_ref/adder_ref.v"
    source.write_text(
        "module adder(input a, output y, output z); assign y=a; assign z=a; endmodule\n"
    )
    expert.write_text(
        "module adder_ref(input a, output y, output z); assign y=a; assign z=a; endmodule\n"
    )
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.email=t@test.test",
            "-c",
            "user.name=Test",
            "commit",
            "-qm",
            "outputs",
        ],
        check=True,
    )
    inv.write_text(json.dumps(inspect_rtlopt(root)))
    rev = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    policy = json.loads(pol.read_text())
    policy["upstream_git_revision"] = rev
    policy["observable_outputs"] = ["y"]  # intentionally omits z
    pol.write_text(json.dumps(policy))
    with pytest.raises(OnboardingError, match="ALL top-level outputs"):
        probe(
            dataset_root=root,
            inventory_file=inv,
            design="adder",
            output_dir=tmp_path / "refused",
            execute_formal=False,
            match_policy=pol,
        )
