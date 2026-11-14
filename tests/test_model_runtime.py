"""Offline tests for the API/vLLM inference adapter (no network or GPU)."""

import hashlib
from types import SimpleNamespace

import pytest

from agents.model_runtime import LLM, SamplingParams


class FakeResponses:
    def __init__(self):
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            id="resp-test", model=kwargs["model"], status="completed",
            output_text="module counter_12; endmodule",
            usage=SimpleNamespace(model_dump=lambda mode: {"output_tokens": 9}),
        )


def test_openai_response_and_replay_trace():
    responses = FakeResponses()
    llm = LLM(
        provider="openai",
        model="test-model",
        client=SimpleNamespace(responses=responses),
    )
    messages = [
        {"role": "system", "content": "Produce Verilog"},
        {"role": "user", "content": "Write counter_12"},
    ]
    output = llm.chat(
        messages=messages,
        sampling_params=SamplingParams(temperature=0.0, max_tokens=100, seed=1),
    )
    assert output[0].outputs[0].text == "module counter_12; endmodule"
    assert responses.calls[0]["max_output_tokens"] == 100
    assert "temperature" not in responses.calls[0]
    trace, = llm.drain_traces()
    assert trace["provider"] == "openai"
    assert trace["revision_verified"] is False
    assert trace["response_id"] == "resp-test"
    assert trace["response"]["sha256"] == hashlib.sha256(
        output[0].outputs[0].text.encode()
    ).hexdigest()
    assert trace["request"]["messages"] == messages
    assert llm.drain_traces() == []


def test_missing_endpoint_rejected():
    with pytest.raises(ValueError, match="base_url"):
        LLM(provider="openai_compatible", model="qwen")


def test_empty_response_rejected_without_fake_evidence():
    fake = SimpleNamespace(responses=SimpleNamespace(create=lambda **_: SimpleNamespace(
        status="completed", output_text="", model="test-model", id="r2", usage=None
    )))
    llm = LLM(provider="openai", model="test-model", client=fake)
    with pytest.raises(ValueError, match="empty text"):
        llm.chat(
            messages=[{"role": "system", "content": "x"}, {"role": "user", "content": "y"}],
            sampling_params=SamplingParams(temperature=None, max_tokens=10),
        )
    assert llm.drain_traces() == []
