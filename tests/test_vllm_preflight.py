import json
from unittest.mock import patch

import pytest

from research.vllm_preflight import PreflightError, check_endpoint

IMAGE = "vllm/vllm-openai@sha256:" + "a" * 64
REV = "b" * 40


class Response:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return json.dumps({"data": [{"id": "rtloopt-model"}]}).encode()


def test_ssh_tunneled_vllm_endpoint_is_confirmed(monkeypatch):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test-not-real")
    with patch("research.vllm_preflight.urlopen", return_value=Response()) as open_:
        record = check_endpoint(
            base_url="http://127.0.0.1:8000/v1", model="rtloopt-model", image=IMAGE, hf_revision=REV
        )
    assert record["status"] == "MODEL_ENDPOINT_CONFIRMED"
    assert record["settings"]["operator_pinned_image"] == IMAGE
    assert "test-not-real" not in json.dumps(record)
    assert open_.call_args[0][0].full_url.endswith("/v1/models")


@pytest.mark.parametrize(
    "url",
    [
        "http://public-gpu.example:8000/v1",
        "https://secret:pw@example.com/v1",
        "https://example.com/v1?token=abc",
        "https://example.com/v2",
    ],
)
def test_unsafe_endpoints_refused(monkeypatch, url):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test")
    with pytest.raises(PreflightError, match="HTTPS"):
        check_endpoint(base_url=url, model="rtloopt-model", image=IMAGE, hf_revision=REV)


def test_missing_model_refused(monkeypatch):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test")
    with patch("research.vllm_preflight.urlopen", return_value=Response()):
        with pytest.raises(PreflightError, match="not present"):
            check_endpoint(
                base_url="https://example.com/v1", model="different", image=IMAGE, hf_revision=REV
            )


def test_missing_pin_refused(monkeypatch):
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test")
    with pytest.raises(PreflightError, match="image digest"):
        check_endpoint(
            base_url="https://example.com/v1", model="x", image="latest", hf_revision=REV
        )
