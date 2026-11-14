"""Provider-neutral model runtime with append-only, replayable inference traces.

Hosted OpenAI uses Responses API. OpenAI-compatible endpoints support vLLM
servers. In-process vLLM is imported lazily so API-only machines need no CUDA.
The runtime never executes EDA or trusts generated claims as measurements.
"""

import hashlib
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from types import SimpleNamespace
from typing import Any


def package_version(name: str) -> str | None:
    try:
        return version(name)
    except PackageNotFoundError:
        return None


@dataclass(frozen=True)
class SamplingParams:
    temperature: float | None
    max_tokens: int
    seed: int | None = None


class LLM:
    """Small adapter matching the Designer's existing vLLM chat contract."""

    def __init__(
        self,
        *,
        model: str,
        provider: str = "vllm",
        revision: str | None = None,
        tokenizer_revision: str | None = None,
        seed: int = 0,
        max_model_len: int = 8192,
        gpu_memory_utilization: float = 0.9,
        base_url: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        client: Any = None,
    ) -> None:
        if provider not in {"openai", "openai_compatible", "vllm"}:
            raise ValueError(f"Unsupported provider: {provider}")
        if not model.strip():
            raise ValueError("Model identifier cannot be empty")
        if provider == "openai_compatible" and not base_url:
            raise ValueError("openai_compatible requires base_url")
        if base_url and ("@" in base_url or "?" in base_url or "#" in base_url):
            raise ValueError("Do not embed credentials or query parameters in base_url")
        if provider == "openai" and base_url is not None:
            raise ValueError("Use the official OpenAI endpoint for provider=openai")
        self.model = model
        self.provider = provider
        self.revision = revision
        self.tokenizer_revision = tokenizer_revision
        self.seed = seed
        self.max_model_len = max_model_len
        self.gpu_memory_utilization = gpu_memory_utilization
        self.base_url = base_url
        self.api_key_env = api_key_env
        self._client = client
        self._local: Any = None
        self._traces: list[dict[str, Any]] = []

    def _api(self) -> Any:
        if self._client is None:
            from openai import OpenAI

            key = os.getenv(self.api_key_env)
            if self.provider == "openai" and not key:
                raise RuntimeError(f"Missing {self.api_key_env}")
            self._client = OpenAI(
                api_key=key or "EMPTY",
                **({"base_url": self.base_url} if self.base_url else {}),
                timeout=180.0,
                max_retries=2,
            )
        return self._client

    def _local_model(self) -> Any:
        if self._local is None:
            from vllm import LLM as VLLM

            self._local = VLLM(
                model=self.model,
                revision=self.revision,
                tokenizer_revision=self.tokenizer_revision,
                seed=self.seed,
                max_model_len=self.max_model_len,
                gpu_memory_utilization=self.gpu_memory_utilization,
            )
        return self._local

    def chat(
        self,
        *,
        messages: list[dict[str, str]],
        sampling_params: SamplingParams,
        use_tqdm: bool = False,
    ) -> list[Any]:
        if sampling_params.max_tokens < 1:
            raise ValueError("max_tokens must be positive")
        if not messages or any(m.get("role") not in {"system", "user"} for m in messages):
            raise ValueError("Only system/user messages are supported by this adapter")

        response_id: str | None = None
        response_status: str | None = None
        usage: Any = None
        if self.provider == "openai":
            if [m["role"] for m in messages] != ["system", "user"]:
                raise ValueError("Responses adapter expects system and user messages")
            parameters = {"max_output_tokens": sampling_params.max_tokens}
            response = self._api().responses.create(
                model=self.model,
                instructions=messages[0]["content"],
                input=messages[1]["content"],
                **parameters,
            )
            response_status = getattr(response, "status", None)
            if response_status not in (None, "completed", "incomplete"):
                raise RuntimeError(f"OpenAI response status: {response_status}")
            output_text = getattr(response, "output_text", "") or ""
            finish_reason = "length" if response_status == "incomplete" else "stop"
            response_id = getattr(response, "id", None)
            returned_model = getattr(response, "model", self.model)
            usage = getattr(response, "usage", None)

        elif self.provider == "openai_compatible":
            parameters = {"max_tokens": sampling_params.max_tokens}
            if sampling_params.temperature is not None:
                parameters["temperature"] = sampling_params.temperature
            response = self._api().chat.completions.create(
                model=self.model,
                messages=messages,
                **parameters,
            )
            choice = response.choices[0]
            output_text = choice.message.content or ""
            finish_reason = choice.finish_reason
            response_id = getattr(response, "id", None)
            returned_model = getattr(response, "model", self.model)
            usage = getattr(response, "usage", None)

        else:
            from vllm import SamplingParams as VLLMSamplingParams

            parameters = {
                "max_tokens": sampling_params.max_tokens,
                "temperature": (
                    sampling_params.temperature
                    if sampling_params.temperature is not None
                    else 0.0
                ),
                "seed": sampling_params.seed if sampling_params.seed is not None else self.seed,
            }
            response = self._local_model().chat(
                messages=messages,
                sampling_params=VLLMSamplingParams(**parameters),
                use_tqdm=use_tqdm,
            )
            output = response[0].outputs[0]
            output_text = output.text
            finish_reason = output.finish_reason
            returned_model = self.model

        if not output_text.strip():
            raise ValueError(f"{self.provider} returned empty text")
        if hasattr(usage, "model_dump"):
            usage = usage.model_dump(mode="json")
        self._traces.append(
            {
                "schema_version": "1.0",
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "provider": self.provider,
                "requested_model": self.model,
                "returned_model": returned_model,
                "requested_revision": self.revision,
                "revision_verified": (
                    self.provider == "vllm"
                    and bool(self.revision)
                    and re.fullmatch(r"[0-9a-f]{40}", self.revision) is not None
                ),
                "response_id": response_id,
                "response_status": response_status,
                "request": {
                    "messages": messages,
                    "parameters_sent": parameters,
                    "requested_temperature": sampling_params.temperature,
                    "requested_seed": sampling_params.seed,
                },
                "response": {
                    "text": output_text,
                    "sha256": hashlib.sha256(output_text.encode("utf-8")).hexdigest(),
                    "finish_reason": finish_reason,
                    "usage": usage,
                },
                "sdk_versions": {
                    "openai": package_version("openai"),
                    "vllm": package_version("vllm"),
                },
            }
        )
        return [SimpleNamespace(outputs=[SimpleNamespace(
            text=output_text, finish_reason=finish_reason
        )])]

    def drain_traces(self) -> list[dict[str, Any]]:
        traces, self._traces = self._traces, []
        return traces
