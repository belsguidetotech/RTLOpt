"""No-network tests for incremental Study D execution and duplicate prevention."""

import json

import pytest

import research.dac_sequential_live as sequential
from research.trial_executor import ExecutionError


def _record(task):
    return {
        **task,
        "status": "COMPLETED",
        "confirmatory_eligible": True,
        "model_usage_audited": True,
        "budget_audited": True,
        "model_calls": 1,
        "total_tokens": 100,
        "measured_cost_usd": 0.003,
        "cost_basis": "PROVIDER_REPORTED_USAGE_COST_USD",
    }


def _setup(monkeypatch, tmp_path, *, failed=False):
    tasks = [
        {
            "trial_id": f"{i:020x}",
            "design_id": "counter_12",
            "arm": "single_shot",
            "seed_requested": i,
        }
        for i in range(9)
    ]
    resources = tmp_path / "resources.toml"
    resources.write_text(
        '[authorization]\nbudget_mode = "per_design_guard"\n'
        "max_inference_usd = 10.0\n"
        "[pricing]\ninput_usd_per_million = 3.0\n"
        "output_usd_per_million = 15.0\n"
        "learner_input_usd_per_million = 0.179\n"
        "learner_output_usd_per_million = 1.4\n"
    )
    schedule = {
        "tasks": [
            *tasks,
            *(
                {
                    "trial_id": f"{(n + 100):020x}",
                    "design_id": design,
                    "arm": "single_shot",
                    "seed_requested": n,
                }
                for design in ("rtlopt_mac", "rtlopt_alu64", "rtlopt_fsm")
                for n in range(9)
            ),
        ],
        "immutable_inputs": {"benchmarks": [{}, {}, {}, {}]},
    }
    monkeypatch.setattr(sequential, "freeze", lambda *args, **kw: schedule)
    monkeypatch.setattr(
        sequential,
        "readiness",
        lambda *args: {"designs": [{"design_id": "counter_12", "blockers": []}]},
    )
    called = []

    def fake_execute(repo, output, schedule, resources, *, selected_trial):
        called.append(selected_trial)
        task = next(t for t in tasks if t["trial_id"] == selected_trial)
        record = _record(task)
        if failed:
            record["confirmatory_eligible"] = False
            record["measured_cost_usd"] = None
            record["total_tokens"] = None
        sequential.projection(output / "trials" / f"{selected_trial}.json", record)

    monkeypatch.setattr(sequential, "execute_trials", fake_execute)
    return tasks, resources, called


def test_runs_nine_sequential_and_resume_does_not_duplicate(monkeypatch, tmp_path):
    tasks, resources, called = _setup(monkeypatch, tmp_path)
    output = tmp_path / "design"
    kwargs = dict(
        repo=tmp_path,
        plan=tmp_path / "plan.toml",
        output=output,
        resource_path=resources,
        design="counter_12",
    )
    first = sequential.run(**kwargs)
    assert first["audited_completed"] == 9
    assert called == [t["trial_id"] for t in tasks]
    again = sequential.run(**kwargs)
    assert again["audited_completed"] == 9
    assert len(called) == 9
    assert (output / "manifests/sequential_results.csv").exists()


def test_stops_before_next_paid_trial_after_bad_receipt(monkeypatch, tmp_path):
    tasks, resources, called = _setup(monkeypatch, tmp_path, failed=True)
    with pytest.raises(ExecutionError, match="lacks audited data"):
        sequential.run(
            tmp_path, tmp_path / "plan.toml", tmp_path / "design", resources, "counter_12"
        )
    assert called == [tasks[0]["trial_id"]]
    summary = json.loads((tmp_path / "design/manifests/sequential_progress.json").read_text())
    assert summary["audited_completed"] == 0
    assert summary["remaining"] == 9


def test_rejects_previous_paid_or_ambiguous_work_without_duplicate(monkeypatch, tmp_path):
    tasks, resources, called = _setup(monkeypatch, tmp_path)
    output = tmp_path / "design"
    sequential.projection(
        output / "trials" / f"{tasks[0]['trial_id']}.json",
        {"model_calls": 1, "status": "INCOMPLETE"},
    )
    with pytest.raises(ExecutionError, match="previous paid or ambiguous"):
        sequential.run(tmp_path, tmp_path / "plan.toml", output, resources, "counter_12")
    assert called == []


def test_http_failure_not_counted_as_audited():
    row = _record({"trial_id": "a" * 20})
    assert sequential.audited(row)
    row["model_usage_audited"] = False
    assert not sequential.audited(row)


def test_named_local_feedback_canary_and_exactly_once_resume(monkeypatch, tmp_path):
    tasks, resources, called = _setup(monkeypatch, tmp_path)
    tasks[3]["arm"] = "local_feedback"
    tasks[3]["seed_requested"] = 11
    original_execute = sequential.execute_trials

    def execute_with_evidence(repo, output, schedule, resources, *, selected_trial):
        original_execute(repo, output, schedule, resources, selected_trial=selected_trial)
        path = output / "trials" / f"{selected_trial}.json"
        record = json.loads(path.read_text())
        record["physical_scoring_runs"] = 1
        record["role_usage"] = {"learner": {"calls": 1, "tokens": 41}}
        sequential.projection(path, record)

    monkeypatch.setattr(sequential, "execute_trials", execute_with_evidence)
    kwargs = dict(
        repo=tmp_path,
        plan=tmp_path / "plan.toml",
        output=tmp_path / "design",
        resource_path=resources,
        design="counter_12",
    )
    canary = sequential.run(
        **kwargs,
        max_trials=1,
        canary_arm="local_feedback",
        require_physical_canary=True,
        require_learner_canary=True,
    )
    assert canary["audited_completed"] == 1
    assert called == [tasks[3]["trial_id"]]
    after_resume = sequential.run(**kwargs)
    assert after_resume["audited_completed"] == 9
    assert len(called) == 9
    assert called.count(tasks[3]["trial_id"]) == 1


def test_named_canary_requires_metered_learner(monkeypatch, tmp_path):
    tasks, resources, called = _setup(monkeypatch, tmp_path)
    tasks[3]["arm"] = "local_feedback"
    tasks[3]["seed_requested"] = 11
    with pytest.raises(ExecutionError, match="Learner evidence"):
        sequential.run(
            tmp_path,
            tmp_path / "plan.toml",
            tmp_path / "design",
            resources,
            "counter_12",
            max_trials=1,
            canary_arm="local_feedback",
            require_learner_canary=True,
        )
    assert called == [tasks[3]["trial_id"]]


def test_canary_executes_one_and_full_resume_skips_that_trial(monkeypatch, tmp_path):
    tasks, resources, called = _setup(monkeypatch, tmp_path)
    kwargs = dict(
        repo=tmp_path,
        plan=tmp_path / "plan.toml",
        output=tmp_path / "design",
        resource_path=resources,
        design="counter_12",
    )
    first = sequential.run(**kwargs, max_trials=1)
    assert first["audited_completed"] == 1
    assert called == [tasks[0]["trial_id"]]
    full = sequential.run(**kwargs)
    assert full["audited_completed"] == 9
    assert called == [task["trial_id"] for task in tasks]


def test_physical_canary_fails_closed_when_no_ppa(monkeypatch, tmp_path):
    tasks, resources, called = _setup(monkeypatch, tmp_path)
    with pytest.raises(ExecutionError, match="no paired PPA"):
        sequential.run(
            tmp_path,
            tmp_path / "plan.toml",
            tmp_path / "design",
            resources,
            "counter_12",
            max_trials=1,
            require_physical_canary=True,
        )
    assert called == [tasks[0]["trial_id"]]
    assert sequential.audited(
        json.loads((tmp_path / "design/trials" / f"{tasks[0]['trial_id']}.json").read_text())
    )


def test_rejects_unsupported_partial_trial_count(monkeypatch, tmp_path):
    _, resources, called = _setup(monkeypatch, tmp_path)
    with pytest.raises(ExecutionError, match="Sequential limit"):
        sequential.run(
            tmp_path,
            tmp_path / "plan.toml",
            tmp_path / "design",
            resources,
            "counter_12",
            max_trials=2,
        )
    assert called == []
