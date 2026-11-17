"""The Sonnet/GLM cohort is prospective; old cohorts and case studies are separate."""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from research.benchmark_harness import PlanError, build_schedule
from research.historical_ppa import audit_case
from research.real_recovery_experiment import execute_case
from research.trial_executor import ExecutionError, MeteredChat, TrialStore, usage

REPO = Path(__file__).resolve().parents[1]
PILOT = REPO / "configs/experiments/dac_sonnet_glm_counter12_pilot_v2.toml"
GENERAL = REPO / "configs/experiments/dac_sonnet_glm_generalization_v2.toml"


def test_pilot_roles_budgets_and_three_independent_trial_slots():
    plan = build_schedule(REPO, PILOT)
    assert plan["task_count"] == 3
    assert {t["arm"] for t in plan["tasks"]} == {
        "single_shot",
        "local_feedback",
        "physical_feedback",
    }
    frozen = plan["immutable_inputs"]
    assert frozen["models"] == ["anthropic/claude-sonnet-4.6"]
    assert frozen["inference"]["provider"] == "amazon-bedrock/global"
    assert frozen["inference"]["send_seed"] is False
    assert frozen["learner"]["model"] == "z-ai/glm-5.3"
    assert frozen["learner"]["provider"] == "wafer/us"
    assert frozen["learner"]["send_seed"] is True
    assert all(t["max_model_calls"] == 8 for t in plan["tasks"])
    assert all(t["max_physical_runs_for_scoring"] == 2 for t in plan["tasks"])


def test_generalization_has_frozen_36_distinct_trial_identities():
    plan = build_schedule(REPO, GENERAL)
    assert plan["task_count"] == 36
    assert len({task["trial_id"] for task in plan["tasks"]}) == 36
    assert {task["seed_requested"] for task in plan["tasks"]} == {11, 23, 37}
    assert len({task["design_id"] for task in plan["tasks"]}) == 4


def test_invalid_provider_slug_and_altered_learner_change_preregistration(tmp_path):
    initial = build_schedule(REPO, PILOT)
    original = PILOT.read_text()
    altered = tmp_path / "cohort.toml"
    altered.write_text(original.replace('provider = "wafer/us"', 'provider = "wafer/us?fallback"'))
    with pytest.raises(PlanError):
        build_schedule(REPO, altered)
    altered.write_text(original.replace('model = "z-ai/glm-5.3"', 'model = "research/alternate"'))
    modified = build_schedule(REPO, altered)
    assert modified["input_fingerprint_sha256"] != initial["input_fingerprint_sha256"]
    assert modified["tasks"][0]["trial_id"] != initial["tasks"][0]["trial_id"]


def test_individual_designer_and_learner_calls_metered_and_fail_closed(tmp_path):
    task = {
        "trial_id": "a" * 20,
        "max_model_calls": 4,
        "max_total_tokens": 24000,
    }
    store = TrialStore(tmp_path, task, "b" * 64)

    class Fake:
        def generate(self, **_kwargs):
            return "test", "stop", {"usage": {"prompt_tokens": 11, "completion_tokens": 17}}

    MeteredChat(Fake(), store, role="designer", model="anthropic/claude-sonnet-4.6").generate(
        system_prompt="s", user_prompt="u", max_tokens=400
    )
    MeteredChat(Fake(), store, role="learner", model="z-ai/glm-5.3").generate(
        system_prompt="s", user_prompt="u", max_tokens=400
    )
    stats = usage(store)
    assert stats["model_calls"] == 2
    assert stats["total_tokens"] == 56
    assert stats["role_usage"]["designer"]["tokens"] == 28
    assert stats["role_usage"]["learner"]["tokens"] == 28
    assert stats["budget_audited"]

    store.append(
        "MODEL_CALL_RESERVED",
        number=3,
        role="learner",
        model="z-ai/glm-5.3",
        allocated_tokens=100,
        max_output_tokens=50,
    )
    store.append(
        "MODEL_CALL_FINISHED",
        number=3,
        role="designer",
        model="anthropic/claude-sonnet-4.6",
        usage={"prompt_tokens": 2, "completion_tokens": 5},
    )
    with pytest.raises(ExecutionError, match="role"):
        usage(store)


@pytest.mark.skipif(
    not all(shutil.which(x) for x in ("iverilog", "vvp", "yosys")),
    reason="Real local RTL tools not installed",
)
def test_actual_local_recovery_does_not_double_dispatch_after_valid_receipt(tmp_path):
    pass_case = execute_case(
        REPO,
        tmp_path,
        fault="after_compile",
        strategy="stateful",
        repetition=1,
        timeout=60,
    )
    repeat_case = execute_case(
        REPO,
        tmp_path,
        fault="after_compile",
        strategy="stateless",
        repetition=1,
        timeout=60,
    )
    tamper_case = execute_case(
        REPO,
        tmp_path,
        fault="tampered_simulation_evidence",
        strategy="stateful",
        repetition=1,
        timeout=60,
    )
    assert pass_case["status"] == "COMPLETED_VERIFIED_LOCAL_GATES"
    assert pass_case["duplicated_actual_eda_commands"] == 0
    assert repeat_case["status"] == "RESTARTED_AND_REVERIFIED_LOCAL_GATES"
    assert repeat_case["duplicated_actual_eda_commands"] > 0
    assert tamper_case["status"] == "SAFE_BLOCK_EVIDENCE_INVALID"
    assert tamper_case["safety_block"]


def test_historical_comparison_requires_matching_actual_sha(tmp_path):
    root = tmp_path / "artifact"
    (root / "physical-evidence/verification").mkdir(parents=True)
    c = root / "physical-evidence/comparison.json"
    v = root / "physical-evidence/verification/verification.json"
    verify = {"status": "PASS", "candidate_sha256": "a" * 64, "golden_sha256": "b" * 64}
    v.write_text(json.dumps(verify), encoding="utf-8")
    m = {}
    for key, base, cand, unit in (
        ("final_stdcell_area_um2", 100, 95, "um2"),
        ("estimated_power_mw", 10, 8, "mW"),
        ("setup_wns_ns", 4, 5, "ns"),
    ):
        m[key] = {
            "status": "COMPARABLE",
            "endpoint": "post_route",
            "settings_sha256": "s" * 64,
            "baseline": base,
            "candidate": cand,
            "absolute_change": cand - base,
            "relative_change_pct": 100 * (cand - base) / base,
            "unit": unit,
        }
    compare = {
        "status": "PASS",
        "run_id": "123",
        "design_id": "rtlopt_mac",
        "candidate_path": "physical/candidates/sampleaaaa.v",
        "candidate_rtl_sha256": "a" * 64,
        "golden_rtl_sha256": "b" * 64,
        "verification_sha256": hashlib.sha256(v.read_bytes()).hexdigest(),
        "settings_sha256": "s" * 64,
        "metrics": m,
        "energy": {"status": "NOT_MEASURED"},
    }
    c.write_text(json.dumps(compare), encoding="utf-8")
    spec = {
        "run_id": 123,
        "design_id": "rtlopt_mac",
        "candidate": "aaaa",
        "comparison_sha256": hashlib.sha256(c.read_bytes()).hexdigest(),
        "verification_sha256": hashlib.sha256(v.read_bytes()).hexdigest(),
    }
    row = audit_case(root, spec)
    assert row["result_category"] == "PARETO_IMPROVEMENT"
    assert row["energy_status"] == "NOT_MEASURED"
    c.write_text(c.read_text().replace('"status": "PASS"', '"status": "FAIL"', 1))
    with pytest.raises(ValueError, match="SHA-256"):
        audit_case(root, spec)
