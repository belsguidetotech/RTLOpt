"""A requested seed must be included in the model configuration, not dropped."""

import pytest

from agents.run_designer import load_designer_kwargs


def test_seed_override_is_forwarded(monkeypatch):
    monkeypatch.setenv("RTLOPT_DESIGNER_PROVIDER", "openai_compatible")
    monkeypatch.setenv("RTLOPT_LLM_MODEL", "cohere/north-mini-code:free")
    monkeypatch.setenv("RTLOPT_LLM_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("RTLOPT_OPENROUTER_PROVIDER", "cohere")
    monkeypatch.setenv("RTLOPT_LLM_SEED", "37")
    assert load_designer_kwargs()["seed"] == 37


@pytest.mark.parametrize("seed", ["-1", "abc", "1.0", str(2**32)])
def test_invalid_trial_seeds_rejected(monkeypatch, seed):
    monkeypatch.setenv("RTLOPT_LLM_SEED", seed)
    with pytest.raises(ValueError, match="RTLOPT_LLM_SEED"):
        load_designer_kwargs()
