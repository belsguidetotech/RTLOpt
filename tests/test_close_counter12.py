"""Smoke/negative tests for the Counter12 evidence closeout."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from research.close_counter12 import (
    CloseoutError,
    _physical_events,
    _tabular,
    _verify_source_snapshot,
)


def test_source_snapshot_pin(tmp_path: Path) -> None:
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True
    )
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
    (repo / "source.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "source.py"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "initial"], check=True)
    commit = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    snap = {
        "orchestrator_source_commit": commit,
        "tracked_source_sha256": {"source.py": hashlib.sha256(b"x = 1\n").hexdigest()},
    }
    _verify_source_snapshot(repo, snap)
    # Working-tree modifications do not retroactively alter the historical frozen commit.
    (repo / "source.py").write_text("x = 2\n", encoding="utf-8")
    _verify_source_snapshot(repo, snap)
    snap["tracked_source_sha256"]["source.py"] = "0" * 64
    with pytest.raises(CloseoutError, match="mismatched"):
        _verify_source_snapshot(repo, snap)


def test_physical_events_no_duplicated_attachment(tmp_path: Path) -> None:
    cid = "counter12-campaign"
    p = tmp_path / f"{cid}-physical.jsonl"
    event = {
        "event": "PHYSICAL_EVALUATION_ATTACHED",
        "campaign_id": f"{cid}-physical",
        "candidate_id": "abc",
        "evaluation_id": "ppa-123-abc-auto-01",
    }
    p.write_text(json.dumps(event) + "\n", encoding="utf-8")
    assert _physical_events(tmp_path, cid) == {"abc": "ppa-123-abc-auto-01"}
    p.write_text(json.dumps(event) + "\n" + json.dumps(event) + "\n", encoding="utf-8")
    with pytest.raises(CloseoutError, match="Duplicate"):
        _physical_events(tmp_path, cid)


def test_missing_physical_event(tmp_path: Path) -> None:
    with pytest.raises(CloseoutError, match="Missing physical ledger"):
        _physical_events(tmp_path, "absent")


def test_table_does_not_infer_gain() -> None:
    entry = _tabular(
        {
            "design_id": "counter_12",
            "candidate_id": "abc",
            "physical_run_id": "123",
            "formal_status": "PROVED",
            "physical_status": "PASS",
            "physical_selection": "NO_GAIN",
            "power_basis": "DEFAULT_ACTIVITY_ESTIMATE",
            "energy_status": "NOT_MEASURED",
            "ppa_metrics": {
                "final_stdcell_area_um2": {
                    "baseline": 4.0,
                    "candidate": 4.0,
                    "candidate_minus_baseline": 0.0,
                }
            },
        },
        "frozen_pilot",
    )
    assert entry["selection"] == "NO_GAIN"
    assert entry["final_stdcell_area_um2_candidate_minus_baseline"] == 0.0
    assert entry["energy_status"] == "NOT_MEASURED"
    assert entry["setup_wns_ns_candidate"] is None


def test_source_path_escape_rejected(tmp_path: Path) -> None:
    snapshot = {
        "orchestrator_source_commit": "0" * 40,
        "tracked_source_sha256": {"../secret": "a" * 64},
    }
    with pytest.raises(CloseoutError, match="Unsafe tracked source"):
        _verify_source_snapshot(tmp_path, snapshot)


def test_verified_row_rejects_mismatched_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import research.collect as collector
    from research.close_counter12 import _verified_row

    ev, cmp = tmp_path / "evaluation.json", tmp_path / "comparison.json"
    ev.write_text("{}", encoding="utf-8")
    cmp.write_text("{}", encoding="utf-8")
    row = {
        "design_id": "counter_12",
        "candidate_id": "abc",
        "physical_run_id": "other",
        "formal_status": "PROVED",
        "physical_status": "PASS",
        "overall_status": "ELIGIBLE",
        "physical_selection": "NO_GAIN",
    }
    monkeypatch.setattr(collector, "collect", lambda **kwargs: row)
    with pytest.raises(CloseoutError, match="Failed verified candidate/run binding"):
        _verified_row(ev, cmp, candidate_id="abc", run_id="123", kind="demo")
