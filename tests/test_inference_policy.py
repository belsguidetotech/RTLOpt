"""Configuration validation without models, credentials or EDA."""

from pathlib import Path

import pytest

from agents.inference.policy import load_inference_policy


def write_policy(tmp_path: Path, maximum: int, budgets: str) -> Path:
    path = tmp_path / "policy.yaml"
    path.write_text(
        "schema_version: 1\n"
        f"model:\n  max_output_tokens: {maximum}\n"
        "stages:\n  default:\n"
        f"    budgets: {budgets}\n",
        encoding="utf-8",
    )
    return path


def test_profiles_load():
    for name in ("openai_compatible", "vllm"):
        policy = load_inference_policy(Path("configs/inference") / f"{name}.yaml")
        assert policy.budgets_for("rtl_generation")
        assert policy.max_output_tokens >= max(policy.budgets_for("rtl_generation"))


def test_override_is_immutable_and_hash_bound(tmp_path):
    original = load_inference_policy(write_policy(tmp_path, 32000, "[1000, 2000]"))
    updated = original.override_initial("new_stage", 1500)
    assert original.budgets_for("new_stage") == (1000, 2000)
    assert updated.budgets_for("new_stage") == (1500, 2000)
    assert updated.sha256 != original.sha256


@pytest.mark.parametrize(
    "budgets", ["[0, 1000]", "[8000, 4000]", "[1000, 1000]", "[1000, 60000]", "[]"]
)
def test_invalid_schedules(tmp_path, budgets):
    with pytest.raises(ValueError):
        load_inference_policy(write_policy(tmp_path, 50000, budgets))


def test_cli_profiles_are_opt_in_and_preserve_seed_options(monkeypatch):
    from agents.run_designer import load_designer_kwargs

    for variable in (
        "RTLOPT_INFERENCE_POLICY",
        "RTLOPT_LLM_MAX_TOKENS",
        "RTLOPT_LLM_HYPOTHESIS_MAX_TOKENS",
        "RTLOPT_LLM_REPAIR_MAX_TOKENS",
    ):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("RTLOPT_DESIGNER_PROVIDER", "openai_compatible")
    monkeypatch.setenv("RTLOPT_LLM_BASE_URL", "https://api.example/v1")
    monkeypatch.setenv("RTLOPT_LLM_SEED", "42")
    monkeypatch.setenv("RTLOPT_LLM_SEND_SEED", "0")
    legacy = load_designer_kwargs()
    assert "inference_policy" not in legacy
    monkeypatch.setenv("RTLOPT_INFERENCE_POLICY", "configs/inference/openai_compatible.yaml")
    monkeypatch.setenv("RTLOPT_LLM_MAX_TOKENS", "8192")
    monkeypatch.setenv("RTLOPT_LLM_REPAIR_MAX_TOKENS", "16384")
    updated = load_designer_kwargs()
    assert updated["max_tokens"] == 8192
    assert updated["inference_policy"].budgets_for("rtl_repair") == (16384, 32768)
    assert updated["seed"] == legacy["seed"] == 42
    assert updated["send_seed"] is legacy["send_seed"] is False


def test_cli_override_cannot_exceed_profile_ceiling(monkeypatch):
    from agents.run_designer import load_configured_inference_policy

    monkeypatch.setenv("RTLOPT_INFERENCE_POLICY", "configs/inference/vllm.yaml")
    monkeypatch.setenv("RTLOPT_LLM_MAX_TOKENS", "8192")
    with pytest.raises(ValueError, match="output limit"):
        load_configured_inference_policy("vllm")


def test_design_lab_hosted_timeout_policy_limits_paid_requests():
    policy = load_inference_policy("configs/inference/design_lab_hosted.yaml")
    assert policy.max_output_tokens == 8192
    assert policy.continue_after_failure is False
    assert policy.budgets_for("hypothesis") == (2048,)
    assert policy.budgets_for("rtl_generation") == (8192,)
    assert policy.budgets_for("rtl_repair") == (8192,)
