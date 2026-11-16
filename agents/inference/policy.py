"""Validated, model-independent inference budget policy."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class InferencePolicy:
    max_output_tokens: int
    schedules: dict[str, tuple[int, ...]]
    continue_after_failure: bool
    sha256: str

    def budgets_for(self, stage: str) -> tuple[int, ...]:
        if not isinstance(stage, str) or not stage:
            raise ValueError("Inference stage must be nonempty")

        return self.schedules.get(stage, self.schedules["default"])

    def override_initial(self, stage: str, budget: int) -> "InferencePolicy":
        """Explicit experiment override; preserve escalation."""
        self._validate_budget(budget)

        existing = self.budgets_for(stage)
        updated = (budget,) + tuple(value for value in existing if value > budget)

        schedules = dict(self.schedules)
        schedules[stage] = updated

        return InferencePolicy(
            max_output_tokens=self.max_output_tokens,
            schedules=schedules,
            continue_after_failure=self.continue_after_failure,
            sha256=_fingerprint(
                self.max_output_tokens,
                schedules,
                self.continue_after_failure,
            ),
        )

    def _validate_budget(self, value: int) -> None:
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or value <= 0
            or value > self.max_output_tokens
        ):
            raise ValueError(
                "Budget must be positive and must not exceed the configured model output limit"
            )


def _fingerprint(
    maximum: int,
    schedules: dict[str, tuple[int, ...]],
    continue_after_failure: bool,
) -> str:
    payload = {
        "max_output_tokens": maximum,
        "schedules": schedules,
        "continue_after_failure": continue_after_failure,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def load_inference_policy(
    path: str | Path,
) -> InferencePolicy:
    """Load policy once and validate before any paid inference."""

    data: Any = yaml.safe_load(Path(path).read_text(encoding="utf-8"))

    if not isinstance(data, dict):
        raise ValueError("Inference policy must be a mapping")

    if data.get("schema_version") != 1:
        raise ValueError("Unsupported inference policy schema")

    maximum = data["model"]["max_output_tokens"]
    if isinstance(maximum, bool) or not isinstance(maximum, int) or maximum <= 0:
        raise ValueError("Invalid model output ceiling")

    stages = data["stages"]
    if not isinstance(stages, dict) or "default" not in stages:
        raise ValueError("A default stage is required")

    schedules = {}

    for stage, settings in stages.items():
        if not isinstance(stage, str) or not stage:
            raise ValueError("Invalid stage name")

        if not isinstance(settings, dict):
            raise ValueError(f"Invalid settings for {stage}")

        budgets = settings.get("budgets")

        if not isinstance(budgets, list) or not budgets:
            raise ValueError(f"{stage} needs a nonempty budget schedule")

        previous = 0

        for value in budgets:
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not previous < value <= maximum
            ):
                raise ValueError(
                    f"{stage}: budgets must strictly increase "
                    "and remain within the model output ceiling"
                )
            previous = value

        schedules[stage] = tuple(budgets)

    recovery = data.get("recovery", {})
    continue_after_failure = recovery.get("continue_campaign_after_inference_failure", True)

    if not isinstance(continue_after_failure, bool):
        raise ValueError("Invalid inference recovery setting")

    return InferencePolicy(
        max_output_tokens=maximum,
        schedules=schedules,
        continue_after_failure=continue_after_failure,
        sha256=_fingerprint(maximum, schedules, continue_after_failure),
    )
