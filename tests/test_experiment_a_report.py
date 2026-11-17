"""Report adapter tests; all temporary outcome values are software fixtures."""

import copy
import json
from pathlib import Path

import pytest

import research.experiment_a_report as report
from research.benchmark_harness import build_schedule
from research.trial_executor import TrialStore, blocked_trial, write_new

REPO = Path(__file__).resolve().parents[1]


def inputs(tmp_path):
    schedule = build_schedule(REPO, REPO / report.PLAN)
    write_new(tmp_path / "manifests/pilot_schedule.json", schedule)
    return schedule


def test_absent_and_blocked_outcomes_remain_unavailable(tmp_path):
    schedule = inputs(tmp_path)
    task = schedule["tasks"][0]
    write_new(tmp_path / "trials" / f"{task['trial_id']}.json", blocked_trial(task, ["NO_KEY"]))
    result = report.export(repo=REPO, results=tmp_path, output=tmp_path / "export")
    assert result["audited_completed_trials"] == 0
    assert sum(row["missing_trial_records"] for row in result["table_ii"]) == 2
    assert sum(row["blocked_not_executed"] for row in result["table_ii"]) == 1
    assert all(row["successes"] is None for row in result["success_at_k"])
    assert len(result["ppa_trajectories"]) == 6
    assert "unavailable" in (tmp_path / "export/table2_optimization_ablation.csv").read_text()
    assert "failures" in (tmp_path / "export/summary.md").read_text()


@pytest.mark.parametrize(
    "corruption",
    ("cohort", "identity", "synthetic", "historical", "duplicate", "unproved_completion"),
)
def test_non_a_evidence_and_unbound_completed_rows_refused(tmp_path, corruption):
    schedule = inputs(tmp_path)
    task = schedule["tasks"][0]
    record = blocked_trial(task, [])
    if corruption == "cohort":
        path = tmp_path / "manifests/pilot_schedule.json"
        changed = copy.deepcopy(schedule)
        changed["experiment_id"] = "Experiment-D"
        path.write_text(json.dumps(changed))
    elif corruption == "identity":
        record["seed_requested"] = 23
    elif corruption in {"synthetic", "historical"}:
        record["evidence_origin"] = corruption.upper()
    elif corruption == "unproved_completion":
        record.update(
            status="COMPLETED", confirmatory_eligible=True, any_verified_ppa_improvement=True
        )
    write_new(tmp_path / "trials/one.json", record)
    if corruption == "duplicate":
        write_new(tmp_path / "trials/two.json", record)
    with pytest.raises(ValueError):
        report.build(repo=REPO, results=tmp_path)


def test_success_at_k_uses_attempt_prefix_and_audited_call_budget(tmp_path, monkeypatch):
    """Aggregation unit only: verifier replaced; no hardware evidence is generated."""
    schedule = inputs(tmp_path)
    task = schedule["tasks"][0]
    store = TrialStore(tmp_path, task, schedule["input_fingerprint_sha256"])
    for attempt in (1, 2):
        store.append("INTENT", key=f"{attempt}:generate")
        number = store.reserve_call(prompt_bytes=1, max_tokens=100)
        store.append(
            "MODEL_CALL_FINISHED",
            number=number,
            usage={"prompt_tokens": 10, "completion_tokens": 20},
        )
    record = blocked_trial(task, [])
    record.update(
        status="COMPLETED",
        confirmatory_eligible=True,
        budget_audited=True,
        feedback_lineage_audited=True,
        any_verified_ppa_improvement=True,
        model_calls=2,
        total_tokens=60,
        physical_scoring_runs=2,
        attempts=[
            {"attempt": 1, "physical_selection": "NO_GAIN"},
            {
                "attempt": 2,
                "physical_selection": "IMPROVEMENT",
                "formal_status": "PROVED",
                "physical_run_id": "123",
                "collected_evidence": {
                    "candidate_sha256": "a" * 64,
                    "ppa_metrics": {
                        "final_stdcell_area_um2": {
                            "baseline": 100,
                            "candidate": 95,
                            "relative_change_pct": -5,
                            "unit": "um2",
                        }
                    },
                },
            },
        ],
    )
    write_new(tmp_path / "trials/fixture.json", record)
    validations = []
    monkeypatch.setattr(report, "validate_completed_trial", lambda *args: validations.append(args))
    result = report.build(repo=REPO, results=tmp_path)
    assert len(validations) == 1
    rows = [row for row in result["success_at_k"] if row["arm"] == task["arm"]]
    assert [row["success_at_k"] for row in rows] == [0, 1]
    assert [row["observed_cumulative_model_calls"] for row in rows] == [1, 2]
    assert [row["observed_cumulative_tokens"] for row in rows] == [30, 60]
    trajectory = next(row for row in result["ppa_trajectories"] if row.get("metric"))
    assert trajectory["candidate_sha256"] == "a" * 64
    assert trajectory["physical_run_id"] == "123"
    assert trajectory["candidate"] == 95
