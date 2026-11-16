"""Retry logic is independent of the model backend and hardware design."""
import pytest

from agents.designer import DesignerAgent
from agents.inference.client import InferenceError
from agents.inference.policy import load_inference_policy


def make_designer(tmp_path):
    policy_path = tmp_path / "policy.yaml"
    policy_path.write_text(
        "schema_version: 1\nmodel:\n  max_output_tokens: 16000\n"
        "stages:\n  default:\n    budgets: [1000]\n"
        "  rtl_generation:\n    budgets: [8000, 16000]\n",
        encoding="utf-8",
    )
    designer = DesignerAgent(
        model="test-model",
        provider="openai_compatible",
        base_url="http://localhost:8000/v1",
        max_tokens=8000,
        hypothesis_max_tokens=1000,
        inference_policy=load_inference_policy(policy_path),
    )
    designer._inference_stage = "rtl_generation"
    return designer


def test_budget_exhaustion_then_success(tmp_path, monkeypatch):
    designer = make_designer(tmp_path)
    budgets = []

    def fake_chat_once(*, system_prompt, user_prompt, max_tokens):
        budgets.append(max_tokens)
        if len(budgets) == 1:
            raise InferenceError("exhausted", code="OUTPUT_BUDGET_EXHAUSTED")
        return "module example; endmodule", "stop"

    monkeypatch.setattr(designer, "_chat_once", fake_chat_once)
    text, finish = designer._chat("system", "user", 8000)
    assert (text, finish) == ("module example; endmodule", "stop")
    assert budgets == [8000, 16000]


def test_truncation_retries_and_stops(tmp_path, monkeypatch):
    designer = make_designer(tmp_path)
    budgets = []

    def fake_chat_once(*, system_prompt, user_prompt, max_tokens):
        budgets.append(max_tokens)
        return "module incomplete;", "length"

    monkeypatch.setattr(designer, "_chat_once", fake_chat_once)
    with pytest.raises(InferenceError, match="budget"):
        designer._chat("system", "user", 8000)
    assert budgets == [8000, 16000]


def test_non_budget_error_is_not_retried(tmp_path, monkeypatch):
    designer = make_designer(tmp_path)
    budgets = []

    def fake_chat_once(*, system_prompt, user_prompt, max_tokens):
        budgets.append(max_tokens)
        raise InferenceError("HTTP 401", code="AUTHENTICATION_FAILED")

    monkeypatch.setattr(designer, "_chat_once", fake_chat_once)
    with pytest.raises(InferenceError):
        designer._chat("system", "user", 8000)
    assert budgets == [8000]
