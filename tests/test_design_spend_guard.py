"""Hermetic spending-controller tests; no OpenRouter or GitHub requests."""

import json

import pytest
from test_trial_executor import task

from research.design_spend_guard import DesignSpendGuard, SpendLimitError
from research.trial_executor import ExecutionError, TrialStore


PRICES = {
    "input_usd_per_million": 3.0,
    "output_usd_per_million": 15.0,
    "learner_input_usd_per_million": 0.179,
    "learner_output_usd_per_million": 1.4,
}


def test_unknown_charge_holds_reservation_and_blocks_later_calls(tmp_path):
    guard = DesignSpendGuard(tmp_path, cap_usd=0.006, pricing=PRICES)
    store = TrialStore(tmp_path, task(), "b" * 64)
    store.spend_guard = guard
    store.reserve_call(prompt_bytes=100, max_tokens=100)
    assert guard.committed() == pytest.approx(0.004872)
    with pytest.raises(ExecutionError, match="DESIGN_INFERENCE_COST_CAP_EXHAUSTED"):
        store.reserve_call(prompt_bytes=100, max_tokens=100)
    assert len([e for e in store.events if e["event"] == "MODEL_CALL_RESERVED"]) == 1


def test_provider_cost_releases_unused_budget_but_never_duplicates(tmp_path):
    guard = DesignSpendGuard(tmp_path, cap_usd=0.006, pricing=PRICES)
    store = TrialStore(tmp_path, task(), "b" * 64)
    store.spend_guard = guard
    number = store.reserve_call(prompt_bytes=100, max_tokens=100)
    store.append(
        "MODEL_CALL_FINISHED",
        number=number,
        cost_usd=0.001,
        cost_basis="PROVIDER_REPORTED_USAGE_COST_USD",
        usage={"prompt_tokens": 5, "completion_tokens": 10},
    )
    assert guard.committed() == pytest.approx(0.001)
    store.reserve_call(prompt_bytes=100, max_tokens=100)
    assert guard.committed() == pytest.approx(0.005872)
    with pytest.raises(ExecutionError, match="DESIGN_INFERENCE_COST_CAP_EXHAUSTED"):
        store.reserve_call(prompt_bytes=100, max_tokens=100)


def test_two_trials_share_one_allocation(tmp_path):
    guard = DesignSpendGuard(tmp_path, cap_usd=0.006, pricing=PRICES)
    first = TrialStore(tmp_path, task(trial="a" * 20), "b" * 64)
    first.spend_guard = guard
    first.reserve_call(prompt_bytes=100, max_tokens=100)
    other = TrialStore(tmp_path, task(trial="c" * 20), "b" * 64)
    other.spend_guard = guard
    with pytest.raises(ExecutionError, match="DESIGN_INFERENCE_COST_CAP_EXHAUSTED"):
        other.reserve_call(prompt_bytes=100, max_tokens=100)


def test_corrupted_or_unpriced_ledger_fails_closed(tmp_path):
    guard = DesignSpendGuard(tmp_path, cap_usd=1, pricing=PRICES)
    store = TrialStore(tmp_path, task(), "b" * 64)
    store.reserve_call(prompt_bytes=1, max_tokens=1)
    with pytest.raises(SpendLimitError, match="Unpriced"):
        guard.committed()
    lines = store.path.read_text().splitlines()
    changed = json.loads(lines[0])
    changed["payload"]["number"] = 999
    store.path.write_text(json.dumps(changed) + "\n")
    with pytest.raises(SpendLimitError, match="Corrupt"):
        guard.committed()


def test_bad_price_is_rejected(tmp_path):
    with pytest.raises(SpendLimitError, match="verified"):
        DesignSpendGuard(tmp_path, cap_usd=10, pricing={**PRICES, "input_usd_per_million": -1})
