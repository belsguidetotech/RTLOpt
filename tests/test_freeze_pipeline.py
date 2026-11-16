"""Source-drift and evidence checks for a pipeline freeze manifest."""

import json
import subprocess
from pathlib import Path

import pytest

from research import freeze_pipeline as mod


def git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def setup(tmp_path: Path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init")
    git(root, "config", "user.email", "test@example.org")
    git(root, "config", "user.name", "Test")
    source = root / "code.py"
    source.write_text("print('pinned')\n")
    git(root, "add", "code.py")
    git(root, "commit", "-m", "freeze")
    monkeypatch.setattr(mod, "TRACKED_INPUTS", ("code.py",))
    files = []
    for name in ("design.toml", "baseline.json", "evaluation.json", "comparison.json"):
        path = root / name
        path.write_text("{}\n")
        files.append(path)
    files[-1].write_text(json.dumps({"run_id": "12345", "repo_commit": "a" * 40}))
    monkeypatch.setattr(
        mod,
        "collect",
        lambda **kw: {
            "formal_status": "PROVED",
            "physical_status": "PASS",
            "overall_status": "ELIGIBLE",
            "physical_run_id": "12345",
            "design_id": "counter_12",
            "candidate_id": "c" * 12,
            "candidate_sha256": "b" * 64,
            "physical_selection": "NO_GAIN",
            "power_basis": "DEFAULT_ACTIVITY_ESTIMATE",
            "evaluation_sha256": "d" * 64,
            "comparison_sha256": "e" * 64,
            "ppa_metrics": {},
        },
    )
    return root, files


def test_freeze_creates_audited_snapshot_without_claiming_gain(tmp_path, monkeypatch):
    root, files = setup(tmp_path, monkeypatch)
    r = mod.freeze_pipeline(
        repo_root=root,
        manifest=files[0],
        baseline=files[1],
        evaluation=files[2],
        comparison=files[3],
    )
    assert r["status"] == "AUDITED_SNAPSHOT"
    assert r["physical_run_id"] == "12345"
    assert r["physical_selection"] == "NO_GAIN"
    assert r["tracked_source_sha256"]["code.py"] == mod._sha256((root / "code.py").read_bytes())
    assert r["orchestrator_source_commit"] != r["physical_execution_commit"]


def test_freeze_refuses_uncommitted_source(tmp_path, monkeypatch):
    root, files = setup(tmp_path, monkeypatch)
    (root / "code.py").write_text("print('changed')\n")
    with pytest.raises(mod.FreezeError, match="Uncommitted execution-critical"):
        mod.freeze_pipeline(
            repo_root=root,
            manifest=files[0],
            baseline=files[1],
            evaluation=files[2],
            comparison=files[3],
        )


def test_freeze_refuses_untracked_required_source(tmp_path, monkeypatch):
    root, files = setup(tmp_path, monkeypatch)
    monkeypatch.setattr(mod, "TRACKED_INPUTS", ("absent.py",))
    with pytest.raises(mod.FreezeError, match="missing/unsafe"):
        mod.freeze_pipeline(
            repo_root=root,
            manifest=files[0],
            baseline=files[1],
            evaluation=files[2],
            comparison=files[3],
        )


def test_freeze_does_not_accept_invalid_research_evidence(tmp_path, monkeypatch):
    root, files = setup(tmp_path, monkeypatch)
    monkeypatch.setattr(
        mod, "collect", lambda **kw: (_ for _ in ()).throw(ValueError("invalid comparison"))
    )
    with pytest.raises(mod.FreezeError, match="invalid comparison"):
        mod.freeze_pipeline(
            repo_root=root,
            manifest=files[0],
            baseline=files[1],
            evaluation=files[2],
            comparison=files[3],
        )
