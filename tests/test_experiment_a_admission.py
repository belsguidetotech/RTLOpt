"""Experiment A cost evidence and authorization gates never infer missing charges."""

import pytest

from research.trial_executor import ExecutionError, MeteredChat, TrialStore, budget_manifest, usage


def make_store(root):
    return TrialStore(
        root,
        {"trial_id": "a" * 20, "max_model_calls": 8, "max_total_tokens": 96000},
        "b" * 64,
    )


@pytest.mark.parametrize("cost", (None, 0.0, 0.0123))
def test_metered_provider_cost_is_observed_or_unavailable(tmp_path, cost):
    class Chat:
        def generate(self, **kwargs):
            return (
                "SYNTHETIC_TEST",
                "stop",
                {
                    "usage": {"prompt_tokens": 5, "completion_tokens": 7},
                    "cost_usd": cost,
                },
            )

    store = make_store(tmp_path)
    MeteredChat(Chat(), store).generate(system_prompt="s", user_prompt="u", max_tokens=20)
    observed = usage(store)
    assert observed["measured_cost_usd"] == cost
    assert observed["cost_basis"] == (
        "UNAVAILABLE_NOT_ZERO" if cost is None else "PROVIDER_REPORTED"
    )
    reloaded = TrialStore(tmp_path, store.task, store.fingerprint)
    assert usage(reloaded) == observed
    receipt = next((store.path.parent / "calls").glob("*.json"))
    receipt.write_text("{}")
    with pytest.raises(ExecutionError, match="tampered"):
        usage(reloaded)


@pytest.mark.parametrize("bad", (-1, float("nan"), True, "0.01"))
def test_invalid_cost_is_not_counted_as_measured(tmp_path, bad):
    store = make_store(tmp_path)
    store.reserve_call(prompt_bytes=2, max_tokens=20)
    # JSON serialization itself refuses NaN; this fixture directly exercises the audit.
    store.events.append(
        {
            "event": "MODEL_CALL_FINISHED",
            "payload": {
                "number": 1,
                "usage": {"prompt_tokens": 1, "completion_tokens": 2},
                "cost_usd": bad,
            },
        }
    )
    assert usage(store)["measured_cost_usd"] is None


def test_pilot_entire_shared_token_budget_fits_ten_dollars():
    from pathlib import Path

    from research.benchmark_harness import build_schedule

    repo = Path(__file__).resolve().parents[1]
    schedule = build_schedule(
        repo, repo / "configs/experiments/dac_sonnet_glm_counter12_pilot_v2.toml"
    )
    rates = {
        "input_usd_per_million": 3.0,
        "output_usd_per_million": 15.0,
        "learner_input_usd_per_million": 0.0699,
        "learner_output_usd_per_million": 1.4,
    }
    budget = budget_manifest(schedule, rates)
    assert budget["estimated_inference_upper_cost_usd"] == pytest.approx(4.32)
    assert budget["estimated_inference_upper_cost_usd"] < 10
