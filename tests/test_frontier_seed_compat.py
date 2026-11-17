"""Offline optional-seed tests; no provider/network calls."""

import importlib.util
import sys
import types
from pathlib import Path

import pytest

from research.enable_frontier_compat import patch_text, plan


def _load_client(tmp_path, source):
    source_path = tmp_path / "client.py"
    source_path.write_text(patch_text("agents/inference/client.py", source))
    spec = importlib.util.spec_from_file_location("seed_compat_test_client", source_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class Session:
    def __init__(self, model):
        self.payload = None
        self.model = model

    def post(self, url, **kwargs):
        self.payload = kwargs["json"]
        assert kwargs["allow_redirects"] is False
        return types.SimpleNamespace(
            status_code=200,
            json=lambda: {
                "model": self.model,
                "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
            },
        )


@pytest.mark.parametrize("send_seed,expected", [(True, True), (False, False)])
def test_client_can_omit_seed_but_pins_provider(tmp_path, monkeypatch, send_seed, expected):
    # This test uses the version of the client used to prepare the patch.
    src_path = Path(__file__).resolve().parent / "fixtures" / "client_prepatch.py.txt"
    source = src_path.read_text()
    module = _load_client(tmp_path, source)
    monkeypatch.setenv("TEST_OPENROUTER_API_KEY", "test-only-not-a-real-credential")
    sess = Session("anthropic/claude-sonnet-4.6")
    client = module.OpenAICompatibleChat(
        module.ChatSettings(
            model="anthropic/claude-sonnet-4.6",
            base_url="https://openrouter.ai/api/v1",
            key_env="TEST_OPENROUTER_API_KEY",
            openrouter_provider="anthropic",
            seed=11,
            send_seed=send_seed,
        ),
        session=sess,
    )
    text, finish, event = client.generate(system_prompt="Reply OK", user_prompt="OK", max_tokens=16)
    assert text == "OK" and finish == "stop"
    assert ("seed" in sess.payload) is expected
    assert (sess.payload.get("seed") == 11) if send_seed else ("seed" not in sess.payload)
    assert sess.payload["provider"]["only"] == ["anthropic"]
    assert sess.payload["provider"]["allow_fallbacks"] is False
    assert event["seed_parameter_sent"] is expected


def test_client_patch_idempotent(tmp_path):
    source = (Path(__file__).resolve().parent / "fixtures" / "client_prepatch.py.txt").read_text()
    once = patch_text("agents/inference/client.py", source)
    assert once == patch_text("agents/inference/client.py", once)
    assert '"seed": self.settings.seed' not in once


def test_patch_preflight_does_not_mutate_on_missing_anchor(tmp_path):
    repo = tmp_path
    for n in ("agents/inference/client.py", "agents/designer.py", "agents/run_designer.py"):
        p = repo / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("unaltered fixture")
    with pytest.raises(ValueError, match="source anchor"):
        plan(repo, execute=True)
    assert (repo / "agents/inference/client.py").read_text() == "unaltered fixture"


def test_designer_patch_integrates_with_observed_constructor():
    source = (Path(__file__).resolve().parent / "fixtures" / "designer_prepatch.py.txt").read_text()
    updated = patch_text("agents/designer.py", source)
    assert "send_seed: bool = True" in updated
    assert "self.send_seed = send_seed" in updated
    assert "send_seed=self.send_seed" in updated
    assert patch_text("agents/designer.py", updated) == updated


def test_designer_loader_patch_integrates_openrouter_settings():
    # Exact anchor blocks from current GitHub run_designer.py, so that
    # diverging local code is rejected rather than partially overwritten.
    source = """    if provider == "openai_compatible":
        endpoint = os.environ.get("RTLOPT_LLM_BASE_URL")
        if not endpoint:
            raise ValueError("Missing endpoint")
        kwargs.update(
            base_url=endpoint,
            api_key_env="RTLOPT_LLM_API_KEY",
            openrouter_provider=os.environ.get("RTLOPT_OPENROUTER_PROVIDER"),
            api_timeout_seconds=float(os.environ.get("RTLOPT_LLM_TIMEOUT", "180")),
        )
        ChatSettings(
            model=model,
            base_url=endpoint,
            openrouter_provider=kwargs["openrouter_provider"],
            temperature=kwargs["temperature"],
            seed=kwargs["seed"],
            timeout_seconds=kwargs["api_timeout_seconds"],
        )
"""
    out = patch_text("agents/run_designer.py", source)
    assert 'send_seed=send_seed == "1"' in out
    assert 'send_seed=kwargs["send_seed"]' in out
    assert patch_text("agents/run_designer.py", out) == out
    compile("def _loader():\n" + out, "run_designer_snippet.py", "exec")
