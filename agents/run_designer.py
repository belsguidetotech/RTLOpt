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
    raw = os.environ.get(env_name) or str(default)
    if not raw.isdecimal() or not 128 <= int(raw) <= 65536:
        raise ValueError(f"{env_name} must be an integer between 128 and 65536")
    return int(raw)


def _send_temperature(env_name: str, default: bool) -> bool:
    raw = os.environ.get(env_name, str(int(default)))
    if raw not in {"0", "1"}:
        raise ValueError(f"{env_name} must be 0 or 1")
    return raw == "1"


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
    provider = os.environ.get("RTLOPT_DESIGNER_PROVIDER") or designer["provider"]
    if provider not in {"vllm", "openai_compatible"}:
        raise ValueError(f"Unsupported Designer provider: {provider}")
    remote = designer.get("remote", {})
    model = os.environ.get("RTLOPT_LLM_MODEL") or (
        remote.get("model", designer["model"])
        if provider == "openai_compatible"
        else designer["model"]
    )
    settings = designer["model_settings"]
    generation = designer["generation"]
    # One project-wide output budget. The hypothesis budget may override it
    # for efficiency without changing RTL generation or repair budgets.
    global_max_tokens = _token_budget("RTLOPT_LLM_MAX_TOKENS", generation["max_tokens"])
    # Research trials must not silently reuse config.yaml's seed=0.
    raw_seed = os.environ.get("RTLOPT_LLM_SEED") or str(generation["seed"])
    if not raw_seed.isdecimal() or not 0 <= int(raw_seed) < 2**32:
        raise ValueError("RTLOPT_LLM_SEED must be a non-negative 32-bit integer")
    kwargs = {
        "provider": provider,
        "model": model,
        "max_model_len": settings["max_model_len"],
        "gpu_memory_utilization": settings["gpu_memory_utilization"],
        "temperature": float(os.environ.get("RTLOPT_LLM_TEMPERATURE") or generation["temperature"]),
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
    send_temperature = _send_temperature("RTLOPT_LLM_SEND_TEMPERATURE", True)
    if provider == "vllm" and not send_temperature:
        raise ValueError("Temperature omission requires a hosted API")
    if provider == "openai_compatible":
        send_seed = os.environ.get("RTLOPT_LLM_SEND_SEED") or str(
            int(remote.get("send_seed", True))
        )
        if send_seed not in {"0", "1"}:
            raise ValueError("RTLOPT_LLM_SEND_SEED must be 0 or 1")
        endpoint = os.environ.get("RTLOPT_LLM_BASE_URL") or remote.get("base_url")
        if not endpoint:
            raise ValueError("Set RTLOPT_LLM_BASE_URL to the concrete /v1 API endpoint")
        kwargs.update(
            base_url=endpoint,
            api_key_env="RTLOPT_LLM_API_KEY",
            openrouter_provider=os.environ.get("RTLOPT_OPENROUTER_PROVIDER")
            or (remote.get("provider") if endpoint == remote.get("base_url") else None),
            api_timeout_seconds=float(
                os.environ.get("RTLOPT_LLM_TIMEOUT") or remote.get("timeout", 180)
            ),
            send_seed=send_seed == "1",
            send_temperature=send_temperature,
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
            send_temperature=kwargs["send_temperature"],
        )
    return kwargs


def load_learner_kwargs(designer: dict) -> dict:
    """Inherit non-secret Designer defaults; independent model/endpoint/key overrides."""
    defaults = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")).get("learner", {})
    endpoint = os.environ.get("RTLOPT_LEARNER_BASE_URL") or designer.get("base_url")
    if not endpoint:
        raise ValueError("Configure an OpenAI-compatible Learner endpoint")
    same_endpoint = endpoint == designer.get("base_url")
    key_env = "RTLOPT_LEARNER_API_KEY"
    if not os.environ.get(key_env) and same_endpoint:
        key_env = designer.get("api_key_env", "RTLOPT_LLM_API_KEY")
    send_seed = os.environ.get("RTLOPT_LEARNER_SEND_SEED") or str(
        int(designer.get("send_seed", True))
    )
    if send_seed not in {"0", "1"}:
        raise ValueError("RTLOPT_LEARNER_SEND_SEED must be 0 or 1")
    return {
        "model": os.environ.get("RTLOPT_LEARNER_MODEL") or designer["model"],
        "base_url": endpoint,
        "provider": os.environ.get("RTLOPT_LEARNER_OPENROUTER_PROVIDER")
        or (designer.get("openrouter_provider") if same_endpoint else None),
        "key_env": key_env,
        "max_tokens": int(
            os.environ.get("RTLOPT_LEARNER_MAX_TOKENS") or defaults.get("max_tokens", 4096)
        ),
        "timeout_seconds": float(
            os.environ.get("RTLOPT_LEARNER_TIMEOUT") or designer.get("api_timeout_seconds", 180)
        ),
        "send_seed": send_seed == "1",
        "send_temperature": _send_temperature(
            "RTLOPT_LEARNER_SEND_TEMPERATURE", designer.get("send_temperature", True)
        ),
        "temperature": float(
            os.environ.get("RTLOPT_LEARNER_TEMPERATURE") or designer.get("temperature", 0)
        ),
        "rtl_context_chars": int(
            os.environ.get("RTLOPT_LEARNER_RTL_CONTEXT_CHARS")
            or defaults.get("rtl_context_chars", 65536)
        ),
        "failure_log_chars": int(
            os.environ.get("RTLOPT_LEARNER_FAILURE_LOG_CHARS")
            or defaults.get("failure_log_chars", 4096)
        ),
    }
