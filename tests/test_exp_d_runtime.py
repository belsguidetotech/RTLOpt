"""Experiment D authorization and recovery safety; no paid or remote effects."""

from pathlib import Path

import pytest
from test_trial_executor import ORIGIN, SyntheticOperations, task

from research.benchmark_harness import build_schedule
from research.trial_executor import (
    ExecutionError,
    TrialStore,
    cohort_authorization_blockers,
    usage,
)
from research.trial_runtime import execute_trial

REPO = Path(__file__).resolve().parents[1]
PLAN = REPO / "configs/experiments/dac_sonnet_glm_generalization_v2.toml"


def test_d_rejects_an_a_approval_and_binds_cohort_fingerprint():
    schedule = build_schedule(REPO, PLAN)
    resources = {"authorization": {"inference": True, "max_inference_usd": 10}}
    blockers = cohort_authorization_blockers(schedule, resources)
    assert "D_AUTHORIZATION_REQUIRED:experiment_id" in blockers
    approval = resources["authorization"]
    approval.update(
        experiment_id=schedule["experiment_id"],
        input_fingerprint_sha256=schedule["input_fingerprint_sha256"],
        pricing_verified=True,
        providers_verified=True,
        github_secrets_verified=True,
        max_paired_physical_runs=72,
        max_remote_physical_usd=0,
    )
    assert cohort_authorization_blockers(schedule, resources) == []
    approval["input_fingerprint_sha256"] = "0" * 64
    assert cohort_authorization_blockers(schedule, resources) == [
        "D_AUTHORIZATION_REQUIRED:input_fingerprint_sha256"
    ]
    approval["max_paired_physical_runs"] = 71
    assert "D_AUTHORIZATION_REQUIRED:max_paired_physical_runs" in cohort_authorization_blockers(
        schedule, resources
    )


def test_lock_refreshes_stale_worker_ledger(tmp_path):
    worker = TrialStore(tmp_path, task(), "b" * 64)
    stale = TrialStore(tmp_path, task(), "b" * 64)
    with worker.exclusive():
        worker.append("RESOURCE_CONFIG", sha256="c" * 64)
    with stale.exclusive():
        assert stale.events == worker.events
        stale.append("OBSERVED")
    loaded = TrialStore(tmp_path, task(), "b" * 64)
    assert len(loaded.events) == 2


def test_resources_are_bound_under_trial_lock_and_change_stops_before_effect(tmp_path):
    store = TrialStore(tmp_path / "results", task(), "b" * 64)
    ops = SyntheticOperations(tmp_path, store)
    first = execute_trial(store, ops, origin=ORIGIN, resource_sha256="c" * 64)
    assert first["status"] == "COMPLETED"
    before = dict(ops.counts)
    resumed = execute_trial(
        TrialStore(store.root, store.task, "b" * 64),
        ops,
        origin=ORIGIN,
        resource_sha256="d" * 64,
    )
    assert resumed["status"] == "INCOMPLETE"
    assert "Authorized runtime resources changed" in resumed["blockers"][0]
    assert dict(ops.counts) == before


def test_usage_rejects_orphan_numbered_provider_receipt(tmp_path):
    store = TrialStore(tmp_path, task(), "b" * 64)
    store.reserve_call(prompt_bytes=1, max_tokens=1)
    store.append(
        "MODEL_CALL_FINISHED", number=2, usage={"prompt_tokens": 1, "completion_tokens": 1}
    )
    with pytest.raises(ExecutionError, match="reservation"):
        usage(store)


def test_negative_role_usage_remains_unknown(tmp_path):
    store = TrialStore(tmp_path, task(), "b" * 64)
    store.reserve_call(prompt_bytes=1, max_tokens=1)
    store.append(
        "MODEL_CALL_FINISHED", number=1, usage={"prompt_tokens": -1, "completion_tokens": 1}
    )
    result = usage(store)
    assert result["total_tokens"] is None
    assert result["role_usage"]["designer"]["tokens"] is None
    assert not result["budget_audited"]


def test_local_verification_requires_yosys_before_physical_dispatch():
    from research.trial_runtime import LiveOperations

    live = object.__new__(LiveOperations)
    live.stage_wall = 675
    live.is_experiment_d = True
    policy = live.local_policy()
    assert set(policy.required_gates) == {
        "compilation",
        "functional_simulation",
        "formal_equivalence",
        "generic_synthesis",
    }
    assert policy.require_formal_proof_for_ppa


def test_other_cohorts_keep_existing_local_gate_policy():
    from agents.schemas import EvaluationPolicy
    from research.trial_runtime import LiveOperations

    live = object.__new__(LiveOperations)
    live.stage_wall = 675
    live.is_experiment_d = False
    assert live.local_policy().required_gates == EvaluationPolicy().required_gates


@pytest.mark.parametrize(
    "relative",
    (
        "scripts/physical/synth_compat.tcl",
        "scripts/env/oss_cad_suite.sh",
        "physical/openroad/counter_12/config.mk",
        "physical/openroad/counter_12/constraint.sdc",
    ),
)
def test_resume_refuses_changed_physical_execution_source(tmp_path, monkeypatch, relative):
    from test_benchmark_harness import _plan, _repo

    import research.trial_executor as executor

    repo = _repo(tmp_path / "repo")
    plan = _plan(repo)
    (repo / "agents").mkdir(exist_ok=True)
    (repo / "agents/config.yaml").write_text("kind: SYNTHETIC_TEST\n")
    (repo / "pyproject.toml").write_text("# SYNTHETIC_TEST\n")
    (repo / "uv.lock").write_text("# SYNTHETIC_TEST\n")
    target = repo / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("# frozen SYNTHETIC_TEST input\n")
    from types import SimpleNamespace

    monkeypatch.setattr(
        executor.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout="a" * 40)
    )
    output = tmp_path / "results"
    executor.freeze(repo, plan, output, resume=False)
    snapshot = executor.source_snapshot(repo)
    assert relative in snapshot["files_sha256"]
    target.write_text("# changed SYNTHETIC_TEST execution setting\n")
    with pytest.raises(ExecutionError, match="implementation changed"):
        executor.freeze(repo, plan, output, resume=True)


@pytest.mark.parametrize(
    "reported", [0, 0.125, None, -1, True, float("nan"), float("inf"), "0.125"]
)
@pytest.mark.parametrize("capture,openrouter", [(True, True), (False, True), (True, False)])
def test_d_cost_capture_requires_openrouter_and_preserves_legacy_capture(
    monkeypatch, tmp_path, reported, capture, openrouter
):
    from test_research_inference import FakeResponse, FakeSession

    from agents.inference.client import ChatSettings, OpenAICompatibleChat
    from research.trial_executor import MeteredChat

    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "SYNTHETIC_TEST_KEY")
    body = {
        "model": "SYNTHETIC_TEST/model",
        "usage": {"prompt_tokens": 1, "completion_tokens": 2, "cost": reported},
        "choices": [{"message": {"content": "SYNTHETIC_TEST"}, "finish_reason": "stop"}],
    }
    client = OpenAICompatibleChat(
        ChatSettings(
            model="SYNTHETIC_TEST/model",
            base_url="https://openrouter.ai/api/v1" if openrouter else "https://example.org/v1",
            openrouter_provider="SYNTHETIC_TEST/provider" if openrouter else None,
            capture_openrouter_cost=capture,
        ),
        session=FakeSession(FakeResponse(body)),
    )
    store = TrialStore(tmp_path, task(), "b" * 64)
    _, _, evidence = MeteredChat(client, store).generate(
        system_prompt="s", user_prompt="u", max_tokens=10
    )
    expected = (
        reported
        if (not capture or openrouter)
        and type(reported) in (int, float)
        and reported >= 0
        and reported < float("inf")
        else None
    )
    assert evidence["cost_usd"] == expected
    assert usage(store)["measured_cost_usd"] == expected
    assert evidence.get("cost_basis") == (
        "PROVIDER_REPORTED_USAGE_COST_USD" if capture and expected is not None else None
    )
    assert store.events[-1]["payload"]["cost_usd"] == expected


def test_cost_sum_requires_a_receipt_for_every_call(tmp_path):
    store = TrialStore(tmp_path, task(experiment_id="dac-sonnet46-glm53-four-design-v2"), "b" * 64)
    assert usage(store)["measured_cost_usd"] is None
    for number, cost in enumerate((0.125, 0.25), 1):
        store.reserve_call(prompt_bytes=1, max_tokens=1)
        store.append(
            "MODEL_CALL_FINISHED",
            number=number,
            usage={"prompt_tokens": 1, "completion_tokens": 1},
            cost_usd=cost,
            cost_basis="PROVIDER_REPORTED_USAGE_COST_USD",
        )
    assert usage(store)["measured_cost_usd"] == 0.375
    store.reserve_call(prompt_bytes=1, max_tokens=1)
    assert usage(store)["measured_cost_usd"] is None
    store.append(
        "MODEL_CALL_FINISHED", number=3, usage={"prompt_tokens": 1, "completion_tokens": 1}
    )
    assert usage(store)["measured_cost_usd"] is None


def test_fixed_price_requires_contractual_max_not_estimate(tmp_path, monkeypatch):
    import hashlib
    import tomllib

    import research.live_resource_config as live_resources

    schedule = build_schedule(REPO, PLAN)
    monkeypatch.setattr(live_resources, "build_schedule", lambda *_: schedule)
    import research.dac_baseline_validation as validation

    monkeypatch.setattr(validation, "validate_baseline", lambda *args: None)
    benchmarks = {}
    for design in schedule["immutable_inputs"]["benchmarks"]:
        relative = f"reference/{design['id']}/baseline_report.json"
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"fixture":true}')
        benchmarks[design["id"]] = {
            "baseline_report": relative,
            "baseline_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    auth = {
        "experiment_id": schedule["experiment_id"],
        "input_fingerprint_sha256": schedule["input_fingerprint_sha256"],
        "inference": True,
        "remote_physical": True,
        "candidate_publication": True,
        "pricing_verified": True,
        "providers_verified": True,
        "github_secrets_verified": True,
        "max_paired_physical_runs": 72,
        "max_remote_physical_usd": 0.0,
        "max_inference_usd": 10.0,
        "max_total_usd": 10.0,
        "contractual_all_inclusive_max_usd_per_trial": 0.03,
        "contractual_price_verified": False,
        "contract_includes_inference_retries_and_physical": True,
    }
    payload = {
        "authorization": auth,
        "execution": {
            "github_repo": "belsguidetotech/RTLOpt",
            "physical_branch": "physical/approved",
        },
        "pricing": {
            "input_usd_per_million": 3.0,
            "output_usd_per_million": 15.0,
            "learner_input_usd_per_million": 1.0,
            "learner_output_usd_per_million": 3.0,
        },
        "benchmarks": benchmarks,
    }
    out = tmp_path / "live.toml"
    with pytest.raises(ValueError, match="verified binding"):
        live_resources.prepare(
            tmp_path,
            PLAN,
            payload,
            out,
            repo_name="belsguidetotech/RTLOpt",
            require_keys=False,
        )
    assert not out.exists()
    auth["contractual_price_verified"] = True
    auth["contract_includes_inference_retries_and_physical"] = False
    with pytest.raises(ValueError, match="include retries"):
        live_resources.prepare(
            tmp_path,
            PLAN,
            payload,
            out,
            repo_name="belsguidetotech/RTLOpt",
            require_keys=False,
        )
    auth["contract_includes_inference_retries_and_physical"] = True
    auth["max_total_usd"] = 1.0
    with pytest.raises(ValueError, match="exceed total approved"):
        live_resources.prepare(
            tmp_path,
            PLAN,
            payload,
            out,
            repo_name="belsguidetotech/RTLOpt",
            require_keys=False,
        )
    auth["max_total_usd"] = 10.0
    summary = live_resources.prepare(
        tmp_path,
        PLAN,
        payload,
        out,
        repo_name="belsguidetotech/RTLOpt",
        require_keys=False,
    )
    assert summary["trials"] == 36
    result = tomllib.loads(out.read_text())
    assert result["authorization"]["max_total_usd"] == 10.0
    assert result["authorization"]["contractual_all_inclusive_max_usd_per_trial"] == 0.03
    # The conservative full-cohort allocation exceeds $10 at real token rates,
    # but incremental admission is valid when the shared guard is enabled.
    auth.pop("contractual_all_inclusive_max_usd_per_trial")
    auth.pop("contractual_price_verified")
    auth.pop("contract_includes_inference_retries_and_physical")
    auth["budget_mode"] = "per_design_guard"
    variable_out = tmp_path / "guarded.toml"
    accepted = live_resources.prepare(
        tmp_path,
        PLAN,
        payload,
        variable_out,
        repo_name="belsguidetotech/RTLOpt",
        require_keys=False,
    )
    assert accepted["per_design_cap_usd"] == 2.5
    assert tomllib.loads(variable_out.read_text())["authorization"]["budget_mode"] == (
        "per_design_guard"
    )


def test_fixed_price_approvals_still_require_original_d_cohort_attestations():
    schedule = build_schedule(REPO, PLAN)
    resources = {
        "authorization": {
            "contractual_all_inclusive_max_usd_per_trial": 0.03,
            "contractual_price_verified": True,
            "max_total_usd": 10.0,
        }
    }
    assert cohort_authorization_blockers(schedule, resources)
