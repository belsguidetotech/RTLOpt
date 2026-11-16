"""Offline deterministic tests: no API key and no network required."""

import json
from dataclasses import dataclass

import pytest

from agents.inference.client import ChatSettings, InferenceError, OpenAICompatibleChat
from agents.run_designer import load_designer_kwargs


@dataclass
class FakeResponse:
    body: dict
    status_code: int = 200

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def test_openrouter_strict_routing_and_trace(monkeypatch):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "secret-token-never-log")
    response = FakeResponse(
        {
            "id": "response-1",
            "model": "example/model",
            "usage": {"prompt_tokens": 23, "completion_tokens": 7, "total_tokens": 30},
            "choices": [
                {"message": {"content": "module counter; endmodule"}, "finish_reason": "stop"}
            ],
        }
    )
    session = FakeSession(response)
    chat = OpenAICompatibleChat(
        ChatSettings(
            model="example/model",
            base_url="https://openrouter.ai/api/v1",
            openrouter_provider="example-provider",
        ),
        session=session,
    )
    text, reason, event = chat.generate(system_prompt="system", user_prompt="user", max_tokens=50)
    assert text == "module counter; endmodule"
    assert reason == "stop"
    assert event["usage"]["prompt_tokens"] == 23
    assert event["model_returned"] == "example/model"
    assert event["provider_actual"] is None  # Cannot claim actual provider without evidence.
    assert event["cost_usd"] is None
    assert "secret-token" not in json.dumps(event)
    url, call = session.calls[0]
    assert url.endswith("/chat/completions")
    assert call["json"]["provider"]["only"] == ["example-provider"]
    assert call["json"]["provider"]["allow_fallbacks"] is False
    assert call["json"]["provider"]["require_parameters"] is True
    assert call["json"]["seed"] == 0
    assert call["allow_redirects"] is False


def test_refuse_unpinned_openrouter_and_insecure_host():
    with pytest.raises(ValueError, match="Pin"):
        ChatSettings(model="example/model", base_url="https://openrouter.ai/api/v1")
    with pytest.raises(ValueError, match="HTTPS"):
        ChatSettings(model="local", base_url="http://example.com/v1")
    with pytest.raises(ValueError, match="credentials"):
        ChatSettings(model="local", base_url="https://user:password@example.com/v1")
    assert ChatSettings(model="local", base_url="http://127.0.0.1:8000/v1")


def test_reject_missing_key_and_response_model_mismatch(monkeypatch):
    monkeypatch.delenv("RTLOPT_LLM_API_KEY", raising=False)
    settings = ChatSettings(model="expected", base_url="https://other-api.example/v1")
    with pytest.raises(InferenceError, match="Set RTLOPT_LLM_API_KEY"):
        OpenAICompatibleChat(settings).generate(system_prompt="s", user_prompt="u", max_tokens=10)
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test-key")
    chat = OpenAICompatibleChat(
        settings,
        session=FakeSession(
            FakeResponse(
                {
                    "model": "other",
                    "choices": [{"message": {"content": "x"}, "finish_reason": "stop"}],
                }
            )
        ),
    )
    with pytest.raises(InferenceError, match="Responding model"):
        chat.generate(system_prompt="s", user_prompt="u", max_tokens=10)


def test_malformed_or_http_error_fails_closed(monkeypatch):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test-key")
    settings = ChatSettings(model="expected", base_url="https://other-api.example/v1")
    for response in (FakeResponse({}, 400), FakeResponse({"model": "expected", "choices": []})):
        with pytest.raises(InferenceError):
            OpenAICompatibleChat(settings, session=FakeSession(response)).generate(
                system_prompt="s", user_prompt="u", max_tokens=10
            )


def test_run_designer_environment_switch(monkeypatch):
    monkeypatch.setenv("RTLOPT_DESIGNER_PROVIDER", "openai_compatible")
    monkeypatch.setenv("RTLOPT_LLM_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("RTLOPT_OPENROUTER_PROVIDER", "provider")
    monkeypatch.setenv("RTLOPT_LLM_MODEL", "example/model")
    kwargs = load_designer_kwargs()
    assert kwargs["provider"] == "openai_compatible"
    assert kwargs["model"] == "example/model"
    assert kwargs["model_revision"] is None
    assert kwargs["base_url"] == "https://openrouter.ai/api/v1"
    assert "api_key" not in kwargs
