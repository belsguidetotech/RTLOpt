"""Regression: prior design bundle contains all 36 frozen trial projections."""

import json

import pytest

from research.failed_run_supersession import verify_supersession


def fixture(tmp_path):
    designs = ("counter_12", "rtlopt_mac", "rtlopt_alu64", "rtlopt_fsm")
    tasks = [
        {"trial_id": f"{i:020x}", "design_id": design}
        for n, design in enumerate(designs)
        for i in range(n * 9, n * 9 + 9)
    ]
    schedule = {
        "input_fingerprint_sha256": "a" * 64,
        "tasks": tasks,
    }
    folder = tmp_path / "results"
    (folder / "manifests").mkdir(parents=True)
    (folder / "trials").mkdir()
    (folder / "manifests/pilot_schedule.json").write_text(
        json.dumps({"input_fingerprint_sha256": "a" * 64})
    )
    for task in tasks:
        own = task["design_id"] == "counter_12"
        (folder / "trials" / f"{task['trial_id']}.json").write_text(
            json.dumps(
                {
                    **task,
                    "status": "COMPLETED" if own else "BLOCKED_NOT_EXECUTED",
                    "model_calls": 2 if own else 0,
                    "confirmatory_eligible": False,
                }
            )
        )
    return schedule


def modify_row(tmp_path, identity, **values):
    path = tmp_path / "results/trials" / f"{identity}.json"
    row = json.loads(path.read_text())
    row.update(values)
    path.write_text(json.dumps(row))


def test_failed_bundle_36_rows_9_attempted_is_valid(tmp_path):
    schedule = fixture(tmp_path)
    verified = verify_supersession(tmp_path, "counter_12", schedule)
    assert verified["attempted_design_trials"] == 9
    assert verified["checked_trial_rows"] == 36
    assert verified["confirmatory_eligible"] == 0


def test_refuses_any_eligible_design_row(tmp_path):
    schedule = fixture(tmp_path)
    modify_row(tmp_path, f"{0:020x}", confirmatory_eligible=True)
    with pytest.raises(ValueError, match="eligible data"):
        verify_supersession(tmp_path, "counter_12", schedule)


def test_refuses_executed_other_design_row(tmp_path):
    schedule = fixture(tmp_path)
    modify_row(tmp_path, f"{9:020x}", status="COMPLETED", model_calls=1)
    with pytest.raises(ValueError, match="Another design"):
        verify_supersession(tmp_path, "counter_12", schedule)


def test_refuses_missing_trial_projection(tmp_path):
    schedule = fixture(tmp_path)
    (tmp_path / "results/trials" / f"{35:020x}.json").unlink()
    with pytest.raises(ValueError, match="all 36"):
        verify_supersession(tmp_path, "counter_12", schedule)


def test_refuses_wrong_fingerprint(tmp_path):
    schedule = fixture(tmp_path)
    schedule["input_fingerprint_sha256"] = "b" * 64
    with pytest.raises(ValueError, match="different frozen"):
        verify_supersession(tmp_path, "counter_12", schedule)
