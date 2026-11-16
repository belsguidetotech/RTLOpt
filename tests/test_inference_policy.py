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


@pytest.mark.parametrize("budgets", ["[0, 1000]", "[8000, 4000]", "[1000, 1000]", "[1000, 60000]", "[]"])
def test_invalid_schedules(tmp_path, budgets):
    with pytest.raises(ValueError):
        load_inference_policy(write_policy(tmp_path, 50000, budgets))
