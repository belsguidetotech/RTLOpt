"""Independent trial accounting; candidates must not inflate sample sizes."""

import hashlib
import json
from pathlib import Path

import pytest

from research.trial_analysis import TrialAnalysisError, analyze


def schedule():
    immutable = {"design": "counter_12", "pins": "demo", "seeds": [11, 23]}
    digest = hashlib.sha256(
        json.dumps(immutable, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "kind": "RTLOPT_RESEARCH_SCHEDULE",
        "input_fingerprint_sha256": digest,
        "immutable_inputs": immutable,
        "tasks": [
            {
                "trial_id": "a" * 20,
                "design_id": "counter_12",
                "arm": "single_shot",
                "split": "pilot",
                "model": "test-model",
                "seed_requested": 11,
                "max_attempts": 2,
                "max_physical_runs_for_scoring": 2,
                "max_model_calls": 10,
                "max_total_tokens": 10000,
            },
            {
                "trial_id": "b" * 20,
                "design_id": "counter_12",
                "arm": "physical_feedback",
                "split": "pilot",
                "model": "test-model",
                "seed_requested": 23,
                "max_attempts": 2,
                "max_physical_runs_for_scoring": 2,
                "max_model_calls": 10,
                "max_total_tokens": 10000,
            },
        ],
    }


def attempt(*, trial="a" * 20, n=1, run="111", selection="NO_GAIN"):
    return {
        "trial_id": f"{trial}-a{n:02d}",
        "design_id": "counter_12",
        "split": "pilot",
        "method": "single_shot" if trial == "a" * 20 else "physical_feedback",
        "model_reported_by_proposal": "test-model",
        "physical_run_id": run,
        "physical_status": "PASS",
        "formal_status": "PROVED",
        "physical_selection": selection,
        "inference_provenance": "HASHED_CALL_EVENTS",
        "inference_summary": {"call_count": 2, "prompt_tokens": 100, "completion_tokens": 300},
    }


def test_trials_not_candidates_are_independent():
    output = analyze(schedule(), [attempt(n=1), attempt(n=2, run="222", selection="IMPROVEMENT")])
    single = next(x for x in output if x["arm"] == "single_shot")
    assert single["attempts_recorded"] == 2
    assert single["any_verified_ppa_improvement"] is True
    assert single["status"] == "ATTEMPTS_RECORDED_NOT_FULLY_AUDITED"
    assert single["model_calls"] == 4
    unrun = next(x for x in output if x["arm"] == "physical_feedback")
    assert unrun["status"] == "NOT_EXECUTED"
    assert unrun["any_verified_ppa_improvement"] is None


def test_duplicate_run_prevented():
    with pytest.raises(TrialAnalysisError, match="duplicate"):
        analyze(schedule(), [attempt(n=1), attempt(n=2, run="111")])


def test_wrong_method_prevented():
    record = attempt()
    record["method"] = "physical_feedback"
    with pytest.raises(TrialAnalysisError, match="differs"):
        analyze(schedule(), [record])


def test_attempt_budget_enforced():
    with pytest.raises(TrialAnalysisError, match="over-budget"):
        analyze(schedule(), [attempt(n=3)])


def test_call_budget_enforced():
    record = attempt()
    record["inference_summary"]["call_count"] = 100
    with pytest.raises(TrialAnalysisError, match="budget"):
        analyze(schedule(), [record])


def test_unverified_usage_flagged_not_imputed():
    record = attempt()
    record["inference_provenance"] = "UNAVAILABLE"
    record["inference_summary"] = {}
    result = next(x for x in analyze(schedule(), [record]) if x["arm"] == "single_shot")
    assert result["model_usage_audited"] is False
    assert result["model_calls"] is None


def test_modified_plan_hash_refused():
    plan = schedule()
    plan["immutable_inputs"]["seeds"] = [17]
    with pytest.raises(TrialAnalysisError, match="frozen plan"):
        analyze(plan, [])


def test_missing_token_usage_is_not_zero_budget_audit():
    record = attempt()
    record["inference_summary"].pop("prompt_tokens")
    result = next(x for x in analyze(schedule(), [record]) if x["arm"] == "single_shot")
    assert not result["model_usage_audited"]
    assert result["total_tokens"] is None


def test_unproved_improvement_is_rejected():
    record = attempt(selection="IMPROVEMENT")
    record["formal_status"] = "NOT_RUN"
    with pytest.raises(TrialAnalysisError, match="proved formal"):
        analyze(schedule(), [record])


def test_all_designs_have_validated_contracts_and_frozen_physical_inputs():
    from research.benchmark_harness import build_schedule

    root = Path(__file__).resolve().parents[1]
    plan = root / "configs/experiments/dac_generalization_v1.toml"
    schedule_data = build_schedule(root, plan)
    assert schedule_data["task_count"] == 36
    assert schedule_data["ready_trial_count"] == 36
    for design in schedule_data["immutable_inputs"]["benchmarks"]:
        assert any(name.endswith("constraint.sdc") for name in design["source_file_sha256"])
        assert any(name.endswith("config.mk") for name in design["source_file_sha256"])
