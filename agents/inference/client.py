"""Auditable OpenAI Chat Completions adapter for OpenRouter and hosted vLLM.

The API key is read from an environment variable and is NEVER serialized.
Remote model response reproducibility is not guaranteed; the captured request,
response, and endpoint hashes are audit evidence, not deterministic replay.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

import requests


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_canonical(value: object) -> str:
    return sha256_text(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


class InferenceError(RuntimeError):
    """Sanitized inference failure with optional non-secret response metadata."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "INFERENCE_ERROR",
        event: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.event = event


@dataclass(frozen=True)
class ChatSettings:
    model: str
    base_url: str
    key_env: str = "RTLOPT_LLM_API_KEY"
    openrouter_provider: str | None = None
    temperature: float = 0.0
    seed: int = 0
    timeout_seconds: float = 180.0
    require_model_match: bool = True
    send_seed: bool = True
    capture_openrouter_cost: bool = False
    max_price: dict[str, float] | None = None
    reasoning_effort: str | None = None
    top_p: float | None = None

    def __post_init__(self) -> None:
        if not self.model or not self.model.strip() or any(c.isspace() for c in self.model):
            raise ValueError("A concrete model ID is required")
        parts = urlsplit(self.base_url)
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("The inference endpoint must not contain credentials or a query")
        if parts.scheme == "http":
            if parts.hostname not in {"localhost", "127.0.0.1", "::1"}:
                raise ValueError("Remote inference must use HTTPS")
        elif parts.scheme != "https":
            raise ValueError("Inference endpoints must use HTTPS or loopback HTTP")
        if not parts.netloc or not parts.path.rstrip("/").endswith("/v1"):
            raise ValueError("Expected OpenAI-compatible endpoint ending in /v1")
        if (
            parts.hostname in {"openrouter.ai", "www.openrouter.ai"}
            and not self.openrouter_provider
        ):
            raise ValueError(
                "Pin RTLOPT_OPENROUTER_PROVIDER for reproducible OpenRouter experiments"
            )
        if self.openrouter_provider and any(c.isspace() for c in self.openrouter_provider):
            raise ValueError("Provider must be a single concrete provider slug")
        if not math.isfinite(self.temperature) or not 0 <= self.temperature <= 2:
            raise ValueError("Invalid sampling temperature")
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError("Invalid API timeout")
        if not self.key_env.isidentifier():
            raise ValueError("Invalid API key environment-variable name")
        if self.reasoning_effort not in {None, "low", "medium", "high"}:
            raise ValueError("Invalid enabled reasoning effort")
        if self.top_p is not None and not 0 < self.top_p <= 1:
            raise ValueError("Invalid top_p")
        if type(self.capture_openrouter_cost) is not bool:
            raise ValueError("capture_openrouter_cost must be a boolean")
        if self.max_price is not None and (
            set(self.max_price) != {"prompt", "completion"}
            or any(
                type(value) not in (int, float) or not math.isfinite(value) or value < 0
                for value in self.max_price.values()
            )
        ):
            raise ValueError("Provider price ceilings must be finite nonnegative USD per million")

    @property
    def safe_endpoint(self) -> str:
        return self.base_url.rstrip("/")


class OpenAICompatibleChat:
    """One fixed-model, non-streaming chat-completion endpoint."""

    def __init__(self, settings: ChatSettings, *, session: Any = None):
        self.settings = settings
        self.session = session or requests.Session()

    def generate(
        self, *, system_prompt: str, user_prompt: str, max_tokens: int
    ) -> tuple[str, str | None, dict[str, Any]]:
        if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or max_tokens <= 0:
            raise ValueError("max_tokens must be positive")
        key = os.environ.get(self.settings.key_env)
        if not key:
            raise InferenceError(f"Set {self.settings.key_env} before executing inference")
        request_body: dict[str, Any] = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": self.settings.temperature,
            "stream": False,
        }
        if self.settings.reasoning_effort is not None:
            request_body["reasoning"] = {"effort": self.settings.reasoning_effort}
        if self.settings.top_p is not None:
            request_body["top_p"] = self.settings.top_p
        if self.settings.send_seed:
            request_body["seed"] = self.settings.seed
        if self.settings.openrouter_provider:
            # No silent provider substitution or routing outside the pinned provider.
            request_body["provider"] = {
                "only": [self.settings.openrouter_provider],
                "allow_fallbacks": False,
                "require_parameters": True,
                "data_collection": "deny",
            }
            if self.settings.max_price is not None:
                request_body["provider"]["max_price"] = dict(self.settings.max_price)
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        request_event = {
            "schema_version": "1.0",
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "backend": "openai_compatible",
            "endpoint": self.settings.safe_endpoint,
            "openrouter_provider_requested": self.settings.openrouter_provider,
            "model_requested": self.settings.model,
            "request_sha256": sha256_canonical(request_body),
            "system_prompt_sha256": sha256_text(system_prompt),
            "user_prompt_sha256": sha256_text(user_prompt),
            "max_tokens_requested": max_tokens,
            "seed_parameter_sent": self.settings.send_seed,
        }
        started = time.monotonic()
        try:
            result = self.session.post(
                self.settings.safe_endpoint + "/chat/completions",
                json=request_body,
                headers=headers,
                timeout=self.settings.timeout_seconds,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            code = "TIMEOUT" if isinstance(exc, requests.Timeout) else "TRANSPORT_ERROR"
            raise InferenceError(
                f"Inference network request failed: {type(exc).__name__}",
                code=code,
                event={
                    **request_event,
                    "latency_seconds": round(time.monotonic() - started, 6),
                    "outcome": code,
                },
            ) from exc
        elapsed = time.monotonic() - started
        if result.status_code != 200:
            # Do not leak an untrusted response body: it may contain credentials or RTL.
            retry_after = getattr(result, "headers", {}).get("Retry-After")
            wait = None
            if retry_after is not None:
                try:
                    wait = float(retry_after)
                except (TypeError, ValueError):
                    try:
                        when = parsedate_to_datetime(retry_after)
                        if when.tzinfo is not None:
                            wait = (when - datetime.now(timezone.utc)).total_seconds()
                    except (TypeError, ValueError, OverflowError):
                        pass
                if wait is not None:
                    wait = max(0.0, wait) if math.isfinite(wait) else None
            raise InferenceError(
                f"Inference endpoint returned HTTP {result.status_code}",
                code=f"HTTP_{result.status_code}",
                event={
                    **request_event,
                    "latency_seconds": round(elapsed, 6),
                    "outcome": f"HTTP_{result.status_code}",
                    "http_status": result.status_code,
                    "retry_after_seconds": wait,
                },
            )
        try:
            payload = result.json()
            if not isinstance(payload, dict):
                raise ValueError("Root response is not an object")
            received_model = payload["model"]
            choices = payload["choices"]
            first = choices[0]
            raw_text = first["message"].get("content")
            finish = first.get("finish_reason")
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise InferenceError("Malformed chat completion response") from exc
        if not isinstance(received_model, str) or not received_model:
            raise InferenceError("Server did not identify the responding model")
        usage = payload.get("usage")
        safe_usage = {
            name: usage.get(name)
            for name in ("prompt_tokens", "completion_tokens", "total_tokens")
            if isinstance(usage, dict)
            and isinstance(usage.get(name), int)
            and not isinstance(usage.get(name), bool)
            and usage[name] >= 0
        }
        if isinstance(usage, dict):
            details = usage.get("completion_tokens_details")
            reasoning_tokens = (
                details.get("reasoning_tokens")
                if isinstance(details, dict)
                else usage.get("reasoning_tokens")
            )
            if (
                isinstance(reasoning_tokens, int)
                and not isinstance(reasoning_tokens, bool)
                and reasoning_tokens >= 0
            ):
                safe_usage["reasoning_tokens"] = reasoning_tokens

        text = raw_text.strip() if isinstance(raw_text, str) else ""
        reported_cost = usage.get("cost") if isinstance(usage, dict) else None
        if (
            isinstance(reported_cost, bool)
            or not isinstance(reported_cost, (int, float))
            or not math.isfinite(reported_cost)
            or reported_cost < 0
        ):
            reported_cost = None
        if self.settings.capture_openrouter_cost and urlsplit(
            self.settings.safe_endpoint
        ).hostname not in {"openrouter.ai", "www.openrouter.ai"}:
            reported_cost = None
        event = {
            **request_event,
            "provider_actual": (
                payload.get("provider") if isinstance(payload.get("provider"), str) else None
            ),
            "model_returned": received_model,
            "response_id": payload.get("id") if isinstance(payload.get("id"), str) else None,
            "system_fingerprint": (
                payload.get("system_fingerprint")
                if isinstance(payload.get("system_fingerprint"), str)
                else None
            ),
            "response_sha256": sha256_text(text) if text else None,
            "finish_reason": finish,
            "usage": safe_usage,
            "latency_seconds": round(elapsed, 6),
            "cost_usd": reported_cost,
            "model_revision_or_weights_digest": None,
            # Keep this stable for existing audit consumers. Budget retry logic
            # can inspect finish_reason without changing the failure code.
            "outcome": "OK" if text else "EMPTY_TEXT",
        }
        if self.settings.capture_openrouter_cost:
            event["cost_basis"] = (
                "PROVIDER_REPORTED_USAGE_COST_USD" if reported_cost is not None else None
            )
        # A rejected completion can still be billable. Keep its identity and
        # token/cost receipt so callers cannot mistake rejection for zero spend.
        if self.settings.require_model_match and received_model != self.settings.model:
            event["outcome"] = "MODEL_MISMATCH"
            raise InferenceError(
                "Responding model differs from pinned requested model",
                code="MODEL_MISMATCH",
                event=event,
            )
        if finish not in {"stop", "length"}:
            event["outcome"] = "UNEXPECTED_TERMINATION"
            raise InferenceError(
                "Unexpected completion termination",
                code="UNEXPECTED_TERMINATION",
                event=event,
            )
        if not text:
            raise InferenceError(
                "Chat completion contains no text "
                f"(finish_reason={finish!r}, "
                f"completion_tokens={safe_usage.get('completion_tokens')}, "
                f"reasoning_tokens={safe_usage.get('reasoning_tokens')}, "
                f"max_tokens={max_tokens}); increase the stage token budget "
                "or use a compatible model",
                code="EMPTY_TEXT",
                event=event,
            )
        return text, finish, event
