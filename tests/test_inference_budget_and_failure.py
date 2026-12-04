"""Regression tests for reasoning-token exhaustion and Designer evidence.

No network or real model required. Academy is present in the normal RTLOpt
installation; a minimal stub supports isolated tests of these pure behaviors.
"""

import asyncio
import json
import sys
import types
from pathlib import Path

import pytest

from agents.inference.client import ChatSettings, InferenceError, OpenAICompatibleChat
from agents.run_designer import load_designer_kwargs


class FakeResponse:
    status_code = 200

    def __init__(self, content, finish="length", completion_tokens=256, reasoning_tokens=256):
        self.body = {
            "model": "test/model",
            "choices": [{"message": {"content": content}, "finish_reason": finish}],
            "usage": {
                "prompt_tokens": 29,
                "completion_tokens": completion_tokens,
                "total_tokens": 29 + completion_tokens,
                "completion_tokens_details": {"reasoning_tokens": reasoning_tokens},
            },
        }

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return next(self.responses)


def _chat(session):
    return OpenAICompatibleChat(
        ChatSettings(model="test/model", base_url="https://api.example/v1"),
        session=session,
    )


def _designer():
    try:
        from agents.designer import DesignerAgent
    except ModuleNotFoundError as exc:
        if exc.name not in {"academy", "academy.agent"}:
            raise
        academy = types.ModuleType("academy")
        module = types.ModuleType("academy.agent")

        class Agent:
            def __init__(self):
                pass

        module.Agent = Agent
        module.action = lambda f: f
        sys.modules["academy"] = academy
        sys.modules["academy.agent"] = module
        from agents.designer import DesignerAgent
    return DesignerAgent


def test_empty_completion_exposes_sanitized_token_metadata(monkeypatch):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "do-not-store-this-test-secret")
    session = FakeSession([FakeResponse(None)])
    with pytest.raises(InferenceError, match="max_tokens=256") as reported:
        _chat(session).generate(
            system_prompt="secret design", user_prompt="secret RTL", max_tokens=256
        )
    error = reported.value
    assert error.code == "EMPTY_TEXT"
    assert error.event["usage"]["reasoning_tokens"] == 256
    assert error.event["finish_reason"] == "length"
    assert error.event["max_tokens_requested"] == 256
    assert error.event["outcome"] == "EMPTY_TEXT"
    assert error.event["response_sha256"] is None
    serialized = json.dumps(error.event)
    assert "do-not-store-this-test-secret" not in serialized
    assert "secret design" not in serialized
    assert "secret RTL" not in serialized


def test_valid_completion_records_token_budget(monkeypatch):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test-key")
    session = FakeSession(
        [FakeResponse("A hypothesis", finish="stop", completion_tokens=245, reasoning_tokens=221)]
    )
    text, finish, evidence = _chat(session).generate(
        system_prompt="system", user_prompt="user", max_tokens=1024
    )
    assert text == "A hypothesis"
    assert finish == "stop"
    assert evidence["max_tokens_requested"] == 1024
    assert evidence["usage"]["reasoning_tokens"] == 221
    assert evidence["outcome"] == "OK"


def test_env_allows_independent_stage_budgets(monkeypatch):
    monkeypatch.setenv("RTLOPT_DESIGNER_PROVIDER", "openai_compatible")
    monkeypatch.setenv("RTLOPT_LLM_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("RTLOPT_OPENROUTER_PROVIDER", "cohere")
    monkeypatch.setenv("RTLOPT_LLM_MODEL", "cohere/north-mini-code:free")
    monkeypatch.setenv("RTLOPT_LLM_HYPOTHESIS_MAX_TOKENS", "1536")
    monkeypatch.setenv("RTLOPT_LLM_MAX_TOKENS", "4096")
    config = load_designer_kwargs()
    assert config["hypothesis_max_tokens"] == 1536
    assert config["max_tokens"] == 4096
    monkeypatch.delenv("RTLOPT_LLM_HYPOTHESIS_MAX_TOKENS")
    assert load_designer_kwargs()["hypothesis_max_tokens"] == 4096
    monkeypatch.setenv("RTLOPT_LLM_HYPOTHESIS_MAX_TOKENS", "nan")
    with pytest.raises(ValueError, match="HYPOTHESIS_MAX_TOKENS"):
        load_designer_kwargs()


def test_truncated_hypothesis_is_not_used_for_rtl_generation(monkeypatch):
    DesignerAgent = _designer()
    d = DesignerAgent(
        provider="openai_compatible",
        model="test/model",
        base_url="https://api.example/v1",
        hypothesis_max_tokens=1024,
    )
    calls = []

    def fake_chat(*, system_prompt, user_prompt, max_tokens):
        calls.append(max_tokens)
        return "Partially written thought", "length"

    monkeypatch.setattr(d, "_chat", fake_chat)
    with pytest.raises(InferenceError, match="truncated") as reported:
        d._generate_design("module counter; endmodule", "spec", {}, "counter")
    assert reported.value.code == "TRUNCATED_HYPOTHESIS"
    assert calls == [1024]  # Never proceed to the RTL generation stage.


def test_designer_persists_failed_call_metadata(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "do-not-store-this-test-secret")
    DesignerAgent = _designer()
    d = DesignerAgent(
        provider="openai_compatible",
        model="test/model",
        base_url="https://api.example/v1",
        hypothesis_max_tokens=1024,
    )
    session = FakeSession([FakeResponse(None, completion_tokens=1024, reasoning_tokens=1024)])
    d._api_client = _chat(session)
    root = tmp_path
    (root / "golden.v").write_text("module counter; endmodule\n", encoding="utf-8")
    (root / "spec.txt").write_text("Sequential counter", encoding="utf-8")
    (root / "baseline.json").write_text('{"overall_status":"PASS"}', encoding="utf-8")

    async def run():
        return await d.generate_verilog(
            str(root / "golden.v"),
            str(root / "spec.txt"),
            str(root / "baseline.json"),
            str(root / "experiments"),
        )

    response = asyncio.run(run())
    assert response["status"] == "INFERENCE_FAILED"
    assert response["error_code"] == "EMPTY_TEXT"
    dirs = list((root / "experiments").iterdir())
    assert len(dirs) == 1
    output = dirs[0]
    assert not (output / "proposal.json").exists()
    assert not (output / "candidate.v").exists()
    failure = json.loads((output / "inference_failure.json").read_text(encoding="utf-8"))
    assert failure["status"] == "INFERENCE_FAILED"
    assert failure["stage"] == "hypothesis"
    assert failure["error_code"] == "EMPTY_TEXT"
    assert failure["events"][0]["usage"]["reasoning_tokens"] == 1024
    assert failure["events"][0]["max_tokens_requested"] == 1024
    assert "do-not-store-this-test-secret" not in json.dumps(failure)
    assert "Sequential counter" not in json.dumps(failure)


def test_designer_success_records_both_stage_budgets(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test-key")
    DesignerAgent = _designer()
    d = DesignerAgent(
        provider="openai_compatible",
        model="test/model",
        base_url="https://api.example/v1",
        hypothesis_max_tokens=1024,
        max_tokens=4096,
    )
    session = FakeSession(
        [
            FakeResponse("Simplify decode logic", "stop", 245, 200),
            FakeResponse("module counter; reg x; endmodule", "stop", 75, 30),
        ]
    )
    d._api_client = _chat(session)
    monkeypatch.setattr(d, "_preflight", lambda *args: ("PASS", None))
    root = tmp_path
    (root / "golden.v").write_text("module counter; endmodule\n", encoding="utf-8")
    (root / "spec.txt").write_text("Sequential counter", encoding="utf-8")
    (root / "baseline.json").write_text('{"overall_status":"PASS"}', encoding="utf-8")

    async def run():
        return await d.generate_verilog(
            str(root / "golden.v"),
            str(root / "spec.txt"),
            str(root / "baseline.json"),
            str(root / "experiments"),
        )

    result = asyncio.run(run())
    record = json.loads(
        (root / "experiments" / result["candidate_id"] / "inference_calls.json").read_text()
    )
    assert record["hypothesis_max_tokens"] == 1024
    assert record["rtl_max_tokens"] == 4096
    assert [e["stage"] for e in record["events"]] == ["hypothesis", "rtl_generation"]
    assert [e["max_tokens_requested"] for e in record["events"]] == [1024, 4096]
    assert [call[1]["json"]["max_tokens"] for call in session.calls] == [1024, 4096]


@pytest.mark.parametrize(
    "cost,expected",
    [(0.0123, 0.0123), (0, 0), (None, None), (-1, None), (True, None), ("0.1", None)],
)
def test_provider_reported_cost_is_preserved_without_invention(monkeypatch, cost, expected):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test-key")
    response = FakeResponse("A hypothesis", finish="stop")
    response.body["usage"]["cost"] = cost
    _, _, evidence = _chat(FakeSession([response])).generate(
        system_prompt="system", user_prompt="user", max_tokens=1024
    )
    assert evidence["cost_usd"] == expected


@pytest.mark.parametrize("rejection", ["model", "finish"])
def test_billable_rejected_response_keeps_usage_receipt(monkeypatch, rejection):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "never-persist-this-key")
    response = FakeResponse("An output", finish="stop", completion_tokens=42)
    response.body["usage"]["cost"] = 0.002
    if rejection == "model":
        response.body["model"] = "other/model"
    else:
        response.body["choices"][0]["finish_reason"] = "content_filter"
    with pytest.raises(InferenceError) as caught:
        _chat(FakeSession([response])).generate(
            system_prompt="system", user_prompt="user", max_tokens=1024
        )
    assert caught.value.event["usage"]["completion_tokens"] == 42
    assert caught.value.event["cost_usd"] == 0.002
    assert caught.value.code in {"MODEL_MISMATCH", "UNEXPECTED_TERMINATION"}
    assert "never-persist-this-key" not in json.dumps(caught.value.event)


def test_openrouter_price_ceiling_uses_dollars_per_million(monkeypatch):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test-key")
    session = FakeSession([FakeResponse("A hypothesis", finish="stop")])
    chat = OpenAICompatibleChat(
        ChatSettings(
            model="test/model",
            base_url="https://openrouter.ai/api/v1",
            openrouter_provider="pinned/provider",
            max_price={"prompt": 3.0, "completion": 15.0},
        ),
        session=session,
    )
    chat.generate(system_prompt="s", user_prompt="u", max_tokens=1024)
    provider = session.calls[0][1]["json"]["provider"]
    assert provider["max_price"] == {"prompt": 3.0, "completion": 15.0}
    assert provider["allow_fallbacks"] is False
    with pytest.raises(ValueError, match="price ceilings"):
        ChatSettings(
            model="test/model",
            base_url="https://api.example/v1",
            max_price={"prompt": -1, "completion": 15},
        )


def test_single_verilog_wrapper_and_orphan_closing_fence():
    from agents.designer import clean_generated_verilog

    rtl = "module counter; reg x; endmodule"
    fence = "\x60\x60\x60"
    assert clean_generated_verilog(rtl) == rtl + "\n"
    assert clean_generated_verilog(fence + "verilog\n" + rtl + "\n" + fence) == rtl + "\n"
    assert clean_generated_verilog(rtl + "\n" + fence) == rtl + "\n"
    for bad in (
        fence + "python\n" + rtl + "\n" + fence,
        fence + "verilog\n" + rtl,
        "module counter;\n" + fence,
        rtl + "\n" + fence + "\n" + fence,
        rtl + "\n" + fence + "\nexplanation",
    ):
        with pytest.raises(ValueError, match="Markdown"):
            clean_generated_verilog(bad)


@pytest.mark.parametrize("status", [429, 502, 503, 504])
def test_transient_http_retry_preserves_request_and_receipts(monkeypatch, status):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test-key")
    d = _designer()(
        provider="openai_compatible",
        model="test/model",
        base_url="https://api.example/v1",
    )
    failure = FakeResponse(None)
    failure.status_code = status
    failure.headers = {"Retry-After": "20"}
    session = FakeSession([failure, FakeResponse("module counter; endmodule", "stop")])
    d._api_client = _chat(session)
    waits = []
    monkeypatch.setattr("agents.designer.time.sleep", waits.append)
    text, finish = d._chat("system", "user", 256)
    assert (text, finish) == ("module counter; endmodule", "stop")
    assert waits == [20]
    assert len(session.calls) == 2
    assert session.calls[0][1]["json"] == session.calls[1][1]["json"]
    failed, success = d._inference_events
    assert failed["http_status"] == status
    assert failed["retry_delay_seconds"] == 20
    assert failed["request_sha256"] == success["request_sha256"]
    assert success["outcome"] == "OK"


@pytest.mark.parametrize(
    ("status", "header", "waits"),
    [(429, {}, [15, 30, 60]), (429, {"Retry-After": "90"}, []), (401, {}, []), (402, {}, [])],
)
def test_http_retry_is_bounded_and_permanent_failures_stop(monkeypatch, status, header, waits):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test-key")
    d = _designer()(
        provider="openai_compatible",
        model="test/model",
        base_url="https://api.example/v1",
    )
    failure = FakeResponse(None)
    failure.status_code = status
    failure.headers = header
    session = FakeSession([failure] * (len(waits) + 1))
    d._api_client = _chat(session)
    observed = []
    monkeypatch.setattr("agents.designer.time.sleep", observed.append)
    with pytest.raises(InferenceError, match=f"HTTP {status}"):
        d._chat("system", "user", 256)
    assert observed == waits
    assert len(d._inference_events) == len(session.calls) == len(waits) + 1
