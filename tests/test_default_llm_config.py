"""Configuration tests: no network inference or real credentials."""

import os

from agents.run_designer import load_designer_kwargs, load_learner_kwargs


def test_defaults_and_same_endpoint_credential_name(monkeypatch):
    for name in tuple(os.environ):
        if name.startswith("RTLOPT_"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "offline-test-only")
    # Empty exports from an interactive shell should not mask defaults.
    monkeypatch.setenv("RTLOPT_LLM_MODEL", "")
    monkeypatch.setenv("RTLOPT_LEARNER_MODEL", "")
    designer = load_designer_kwargs()
    learner = load_learner_kwargs(designer)
    assert designer["model"] == learner["model"] == "qwen/qwen3-coder-30b-a3b-instruct"
    assert designer["base_url"] == learner["base_url"] == "https://openrouter.ai/api/v1"
    assert designer["openrouter_provider"] == learner["provider"] == "siliconflow/fp8"
    assert designer["send_seed"] is learner["send_seed"] is False
    assert learner["key_env"] == "RTLOPT_LLM_API_KEY"
    assert "offline-test-only" not in repr(designer) + repr(learner)
    monkeypatch.setenv("RTLOPT_LEARNER_MODEL", "example/other")
    assert load_learner_kwargs(designer)["model"] == "example/other"
    monkeypatch.setenv("RTLOPT_LEARNER_BASE_URL", "https://other.example/v1")
    separate = load_learner_kwargs(designer)
    assert separate["key_env"] == "RTLOPT_LEARNER_API_KEY"
    assert separate["provider"] is None
