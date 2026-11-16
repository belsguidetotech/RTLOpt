"""Cross-design physical settings are pinned independently of Counter12."""

import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from test_orfs_pair import _physical, _setup

from rtlbaseline.backends.orfs_pair import compare_pair, prepare_pair


def test_explicit_pins_survive_staging_and_scoring(tmp_path: Path):
    repo, flow, _candidate, verification, _ = _setup(tmp_path)
    original = repo / "configs/toolchains/openroad_orfs.toml"
    alternative = repo / "configs/toolchains/rtlopt_fsm_orfs.toml"
    shutil.copyfile(original, alternative)
    path = "configs/toolchains/rtlopt_fsm_orfs.toml"
    manifest = tmp_path / "evidence/manifest.json"
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        record = prepare_pair(
            repo_root=repo,
            flow_dir=flow,
            candidate="candidates/optimized.v",
            verification_path=verification,
            output_path=manifest,
            pins_file=path,
        )
        assert record["pins_file"] == path
        assert len(record["input_hashes"]["pins"]) == 64
        with patch("rtlbaseline.backends.orfs_pair.parse_openroad_artifact") as parser:
            parser.side_effect = [_physical(100), _physical(95)]
            result = compare_pair(
                repo_root=repo,
                flow_dir=flow,
                manifest_path=manifest,
                verification_path=verification,
                output_path=tmp_path / "evidence/comparison.json",
                pins_file=path,
            )
        assert result["status"] == "PASS"
        with pytest.raises(ValueError, match="changed"):
            compare_pair(
                repo_root=repo,
                flow_dir=flow,
                manifest_path=manifest,
                verification_path=verification,
                output_path=tmp_path / "evidence/wrong.json",
            )


def test_absolute_and_parent_pins_path_rejected(tmp_path: Path):
    repo, flow, _candidate, verification, _ = _setup(tmp_path)
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        for bad in ("../other.toml", "/tmp/other.toml"):
            with pytest.raises(ValueError, match="Unsafe|repository-relative"):
                prepare_pair(
                    repo_root=repo,
                    flow_dir=flow,
                    candidate="candidates/optimized.v",
                    verification_path=verification,
                    output_path=tmp_path / "evidence/manifest.json",
                    pins_file=bad,
                )


def test_pins_change_after_staging_is_rejected(tmp_path: Path):
    repo, flow, _candidate, verification, _ = _setup(tmp_path)
    original = repo / "configs/toolchains/openroad_orfs.toml"
    alternate = repo / "configs/toolchains/rtlopt_fsm_orfs.toml"
    shutil.copyfile(original, alternate)
    pins = "configs/toolchains/rtlopt_fsm_orfs.toml"
    manifest = tmp_path / "evidence/manifest.json"
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        prepare_pair(
            repo_root=repo,
            flow_dir=flow,
            candidate="candidates/optimized.v",
            verification_path=verification,
            output_path=manifest,
            pins_file=pins,
        )
        alternate.write_text(alternate.read_text() + "\n# changed after freeze\n")
        with pytest.raises(ValueError, match="changed"):
            compare_pair(
                repo_root=repo,
                flow_dir=flow,
                manifest_path=manifest,
                verification_path=verification,
                output_path=tmp_path / "evidence/invalid.json",
                pins_file=pins,
            )
