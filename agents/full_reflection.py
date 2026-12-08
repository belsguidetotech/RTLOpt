"""Physical-aware reflection adapter for the native Academy campaign.

Fresh v2.1 experiments only. Successful receipts are replayed without inference;
ambiguous paid requests and exhausted reflection tasks fail closed.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from agents.context import sha256_file
from agents.full_reflective_archive import (
    ReflectionError,
    ReflectiveConfig,
    ReflectiveLearner,
    _parse_summary,
)
from agents.inference.client import ChatSettings, InferenceError, OpenAICompatibleChat, sha256_text
from agents.schemas import EvaluationResult


@dataclass(frozen=True)
class FullReflectionConfig:
    model: str = "z-ai/glm-4.7-flash"
    provider: str = "cloudflare"
    base_url: str = "https://openrouter.ai/api/v1"
    reasoning_effort: str = "low"
    temperature: float = 0.7
    top_p: float = 1.0
    initial_tokens: int = 16384
    ceiling_tokens: int = 32768
    timeout_seconds: float = 600.0
    max_calls: int = 3
    key_env: str = "RTLOPT_LEARNER_API_KEY"

    def __post_init__(self):
        if self.reasoning_effort not in {"low", "medium", "high"}:
            raise ValueError("Reflective reasoning must remain enabled")
        if not (256 <= self.initial_tokens <= 16384 <= self.ceiling_tokens <= 65536):
            raise ValueError("Invalid reflection completion budgets")
        if not 1 <= self.max_calls <= 5:
            raise ValueError("Reflection calls must be bounded to 1..5")
        if not 0 < self.timeout_seconds <= 900:
            raise ValueError("Invalid reflection timeout")
        self.chat_settings()

    @classmethod
    def from_env(cls):
        return cls(
            model=os.environ.get("RTLOPT_LEARNER_MODEL", cls.model),
            provider=os.environ.get("RTLOPT_LEARNER_OPENROUTER_PROVIDER", cls.provider),
            base_url=os.environ.get("RTLOPT_LEARNER_BASE_URL", cls.base_url),
            reasoning_effort=os.environ.get("RTLOPT_LEARNER_REASONING", cls.reasoning_effort),
            initial_tokens=int(os.environ.get("RTLOPT_FULL_LEARNER_INITIAL_TOKENS", "16384")),
            ceiling_tokens=int(os.environ.get("RTLOPT_FULL_LEARNER_CEILING_TOKENS", "32768")),
            timeout_seconds=float(os.environ.get("RTLOPT_FULL_LEARNER_TIMEOUT", "600")),
            max_calls=int(os.environ.get("RTLOPT_FULL_LEARNER_MAX_CALLS", "3")),
        )

    def chat_settings(self):
        return ChatSettings(
            model=self.model,
            base_url=self.base_url,
            key_env=self.key_env,
            openrouter_provider=self.provider,
            temperature=self.temperature,
            top_p=self.top_p,
            reasoning_effort=self.reasoning_effort,
            timeout_seconds=self.timeout_seconds,
            send_seed=False,
        )


def _exclusive_json(path: Path, data: dict):
    """Write immutable receipt; fsync file and containing directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


RETRYABLE = {
    "EMPTY_TEXT",
    "UNEXPECTED_TERMINATION",
    "TIMEOUT",
    "TRANSPORT_ERROR",
    "HTTP_429",
    "HTTP_500",
    "HTTP_502",
    "HTTP_503",
    "HTTP_504",
    "TRUNCATED",
    "INVALID_JSON",
    "NOT_OBJECT",
    "MISSING_FIELDS",
    "WRONG_FIELD_TYPE",
    "FIELD_LENGTH",
}


class AuditedChat:
    def __init__(self, config: FullReflectionConfig, journal: Path, *, chat=None, sleep=time.sleep):
        self.config, self.journal = config, journal
        self.chat = chat or OpenAICompatibleChat(config.chat_settings())
        self.sleep = sleep

    def generate(self, *, system_prompt: str, user_prompt: str, max_tokens: int):
        # No invisible replay of an old intent. The adapter is used for fresh
        # reflection tasks; accepted receipts are recovered by FullReflector.
        if self.journal.exists() and any(self.journal.iterdir()):
            raise InferenceError(
                "Existing inference journal requires reconciliation", code="JOURNAL_EXISTS"
            )
        tokens = max_tokens
        for i in range(1, self.config.max_calls + 1):
            prefix = self.journal / f"{i:02d}"
            intent = prefix.with_suffix(".intent.json")
            result = prefix.with_suffix(".result.json")
            _exclusive_json(
                intent,
                {
                    "attempt": i,
                    "model": self.config.model,
                    "provider": self.config.provider,
                    "reasoning_effort": self.config.reasoning_effort,
                    "max_tokens": tokens,
                    "system_prompt_sha256": sha256_text(system_prompt),
                    "user_prompt_sha256": sha256_text(user_prompt),
                },
            )
            event = None
            try:
                response, finish, event = self.chat.generate(
                    system_prompt=system_prompt, user_prompt=user_prompt, max_tokens=tokens
                )
                if finish != "stop":
                    raise ReflectionError("Incomplete reflection", code="TRUNCATED")
                _parse_summary(response)
            except (InferenceError, ReflectionError) as exc:
                if isinstance(exc, InferenceError):
                    event = exc.event or event
                code = exc.code
                _exclusive_json(
                    result,
                    {
                        "attempt": i,
                        "status": "FAILED",
                        "failure_code": code,
                        "intent_sha256": sha256_file(intent),
                        "inference": event,
                    },
                )
                if code in {"TIMEOUT", "TRANSPORT_ERROR"} and not (event or {}).get("response_id"):
                    # A disconnected client does not prove the paid call stopped.
                    raise
                if code not in RETRYABLE or i >= self.config.max_calls:
                    raise
                if code == "TRUNCATED" or (
                    code == "EMPTY_TEXT" and (event or {}).get("finish_reason") == "length"
                ):
                    tokens = min(self.config.ceiling_tokens, tokens * 2)
                retry_after = (event or {}).get("retry_after_seconds")
                delay = min(60.0, max(2.0**i, float(retry_after or 0)))
                print(f"FULL GLM RETRY {i}: {code}; next max_tokens={tokens}", flush=True)
                self.sleep(delay)
                continue
            _exclusive_json(
                result,
                {
                    "attempt": i,
                    "status": "ACCEPTED",
                    "intent_sha256": sha256_file(intent),
                    "inference": event,
                    "strategy_sha256": sha256_text(response),
                },
            )
            return response, finish, event
        raise AssertionError("unreachable retry state")


def reconstruct_feedback(strategy: dict, deterministic: str) -> str:
    data, _ = _parse_summary(json.dumps(strategy))
    added = (
        "\nUNVERIFIED_REFLECTIVE_STRATEGY: "
        f"{data['next_transformation'][:365]} "
        f"Outcome: {data['diagnosis'][:220]} "
        f"General lesson: {data['lesson'][:220]} "
        f"Risk to prove/test: {data['risk'][:170]} "
        "Never assume PPA or functional correctness without EDA proof."
    )
    if len(added) >= 2048:
        raise RuntimeError("Reflection feedback budget exceeded")
    return deterministic[: 2048 - len(added)] + added


class FullReflector:
    def __init__(self, config: FullReflectionConfig, root: Path, campaign_id: str, seed: int):
        self.config, self.root, self.campaign_id, self.seed = config, root, campaign_id, seed

    def reflect(self, evaluation_path: Path, deterministic_feedback: str) -> str:
        result = EvaluationResult.model_validate_json(evaluation_path.read_bytes())
        candidate = self.root / result.candidate_id
        audit = candidate / "reflections"
        receipt_path = audit / f"{self.campaign_id}-unified.json"
        journal = audit / "unified-inference"
        seal = audit / f"{self.campaign_id}-unified.seal.json"
        if receipt_path.exists():
            receipt = json.loads(receipt_path.read_bytes())
            if receipt.get("status") != "REFLECTION_ACCEPTED":
                raise RuntimeError(f"Exhausted reflection; preserve and reconcile {receipt_path}")
            if not seal.is_file():
                raise RuntimeError(
                    f"Unsealed reflection receipt requires reconciliation: {receipt_path}"
                )
            if json.loads(seal.read_bytes()).get("receipt_sha256") != sha256_file(receipt_path):
                raise RuntimeError("Reflection receipt changed")
            expected = {
                "evaluation_sha256": sha256_file(evaluation_path),
                "candidate_sha256": sha256_file(candidate / "candidate.v"),
                "reference_sha256": sha256_file(
                    Path(result.request.design_context.golden_rtl_files[0].path)
                ),
                "deterministic_feedback_sha256": sha256_text(deterministic_feedback),
                "model_requested": self.config.model,
                "provider_requested": self.config.provider,
            }
            if any(receipt.get(k) != v for k, v in expected.items()):
                raise RuntimeError("Reflection input identity changed")
            feedback = reconstruct_feedback(receipt["strategy"], deterministic_feedback)
            if sha256_text(feedback) != receipt.get("feedback_sha256"):
                raise RuntimeError("Reconstructed feedback hash differs from receipt")
            print(f"FULL GLM REPLAY: {result.candidate_id}", flush=True)
            return feedback
        if journal.exists() and any(journal.iterdir()):
            raise RuntimeError(f"Unreconciled prior paid inference: {journal}")
        reflector = ReflectiveLearner(
            ReflectiveConfig(
                model=self.config.model,
                base_url=self.config.base_url,
                provider=self.config.provider,
                seed=self.seed,
                max_tokens=self.config.initial_tokens,
                timeout_seconds=self.config.timeout_seconds,
                key_env=self.config.key_env,
                send_seed=False,
            ),
            chat=AuditedChat(self.config, journal),
        )
        feedback = reflector.refine(
            evaluation_path=evaluation_path,
            deterministic_feedback=deterministic_feedback,
            output_dir=self.root,
            campaign_id=self.campaign_id,
            phase="unified",
        )
        receipt = json.loads(receipt_path.read_bytes())
        if receipt.get("status") != "REFLECTION_ACCEPTED":
            raise RuntimeError(f"Full GLM reflection failed; campaign suspended: {receipt_path}")
        if (
            feedback != reconstruct_feedback(receipt["strategy"], deterministic_feedback)
            or sha256_text(feedback) != receipt["feedback_sha256"]
        ):
            raise RuntimeError("Feedback does not match reflection receipt")
        _exclusive_json(
            seal,
            {"receipt_sha256": sha256_file(receipt_path), "feedback_sha256": sha256_text(feedback)},
        )
        print(f"FULL GLM REFLECTION ACCEPTED: {result.candidate_id}", flush=True)
        return feedback
