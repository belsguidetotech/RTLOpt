"""Configuration for bounded Designer inference."""

import os
from pathlib import Path

import yaml

from agents.inference.policy import InferencePolicy, load_inference_policy

# --------------------------------------------------
# Benchmark configuration
# --------------------------------------------------

CONFIG_PATH = Path(__file__).with_name("config.yaml")


def _token_budget(env_name: str, default: int) -> int:
    """Parse bounded token budgets; fail before starting a costly inference call."""
    raw = os.environ.get(env_name, str(default))
    if not raw.isdecimal() or not 128 <= int(raw) <= 65536:
        raise ValueError(f"{env_name} must be an integer between 128 and 65536")
    return int(raw)


def load_configured_inference_policy(provider: str) -> InferencePolicy | None:
    """Opt into a validated retry profile without changing legacy token defaults."""
    profile = os.environ.get("RTLOPT_INFERENCE_POLICY")
    if profile is None:
        return None
    if provider not in {"vllm", "openai_compatible"}:
        raise ValueError(f"Unsupported Designer provider: {provider}")
    policy = load_inference_policy(profile)
    for stage, variable in {
        "rtl_generation": "RTLOPT_LLM_MAX_TOKENS",
        "hypothesis": "RTLOPT_LLM_HYPOTHESIS_MAX_TOKENS",
        "rtl_repair": "RTLOPT_LLM_REPAIR_MAX_TOKENS",
    }.items():
        if variable in os.environ:
            policy = policy.override_initial(stage, _token_budget(variable, 2048))
    return policy


def load_designer_kwargs() -> dict:
    """Load YAML defaults with explicit environment overrides; never read keys into logs."""
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    designer = config["designer"]
    provider = os.environ.get("RTLOPT_DESIGNER_PROVIDER", designer["provider"])
    if provider not in {"vllm", "openai_compatible"}:
        raise ValueError(f"Unsupported Designer provider: {provider}")
    model = os.environ.get("RTLOPT_LLM_MODEL", designer["model"])
    settings = designer["model_settings"]
    generation = designer["generation"]
    # One project-wide output budget. The hypothesis budget may override it
    # for efficiency without changing RTL generation or repair budgets.
    global_max_tokens = _token_budget("RTLOPT_LLM_MAX_TOKENS", generation["max_tokens"])
    # Research trials must not silently reuse config.yaml's seed=0.
    raw_seed = os.environ.get("RTLOPT_LLM_SEED", str(generation["seed"]))
    if not raw_seed.isdecimal() or not 0 <= int(raw_seed) < 2**32:
        raise ValueError("RTLOPT_LLM_SEED must be a non-negative 32-bit integer")
    kwargs = {
        "provider": provider,
        "model": model,
        "max_model_len": settings["max_model_len"],
        "gpu_memory_utilization": settings["gpu_memory_utilization"],
        "temperature": float(os.environ.get("RTLOPT_LLM_TEMPERATURE", generation["temperature"])),
        "max_tokens": global_max_tokens,
        "hypothesis_max_tokens": _token_budget(
            "RTLOPT_LLM_HYPOTHESIS_MAX_TOKENS", global_max_tokens
        ),
        "model_revision": (
            settings["revision"]
            if provider == "vllm"
            else os.environ.get("RTLOPT_LLM_MODEL_REVISION")
        ),
        "seed": int(raw_seed),
    }
    inference_policy = load_configured_inference_policy(provider)
    if inference_policy is not None:
        kwargs.update(
            inference_policy=inference_policy,
            max_tokens=inference_policy.budgets_for("rtl_generation")[0],
            hypothesis_max_tokens=inference_policy.budgets_for("hypothesis")[0],
        )
    if provider == "openai_compatible":
        send_seed = os.environ.get("RTLOPT_LLM_SEND_SEED", "1")
        if send_seed not in {"0", "1"}:
            raise ValueError("RTLOPT_LLM_SEND_SEED must be 0 or 1")
        endpoint = os.environ.get("RTLOPT_LLM_BASE_URL")
        if not endpoint:
            raise ValueError("Set RTLOPT_LLM_BASE_URL to the concrete /v1 API endpoint")
        kwargs.update(
            base_url=endpoint,
            api_key_env="RTLOPT_LLM_API_KEY",
            openrouter_provider=os.environ.get("RTLOPT_OPENROUTER_PROVIDER"),
            api_timeout_seconds=float(os.environ.get("RTLOPT_LLM_TIMEOUT", "180")),
            send_seed=send_seed == "1",
        )
        # Validate routing security and endpoint at configuration load time.
        from agents.inference.client import ChatSettings

        ChatSettings(
            model=model,
            base_url=endpoint,
            openrouter_provider=kwargs["openrouter_provider"],
            temperature=kwargs["temperature"],
            seed=kwargs["seed"],
            timeout_seconds=kwargs["api_timeout_seconds"],
            send_seed=kwargs["send_seed"],
        )
    return kwargs
