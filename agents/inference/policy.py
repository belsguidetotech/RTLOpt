"""Model-neutral, configuration-driven inference output schedules."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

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

    def override_initial(self, stage: str, budget: int) -> InferencePolicy:
        if isinstance(budget, bool) or not isinstance(budget, int):
            raise ValueError("Budget must be an integer")
        if not 0 < budget <= self.max_output_tokens:
            raise ValueError("Budget exceeds configured model output limit")
        current = self.budgets_for(stage)
        updated = (budget, *(value for value in current if value > budget))
        schedules = {**self.schedules, stage: updated}
        return _make_policy(self.max_output_tokens, schedules, self.continue_after_failure)


def _make_policy(
    maximum: int, schedules: dict[str, tuple[int, ...]], continue_after_failure: bool
) -> InferencePolicy:
    record = {
        "max_output_tokens": maximum,
        "schedules": schedules,
        "continue_after_failure": continue_after_failure,
    }
    digest = hashlib.sha256(
        json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return InferencePolicy(maximum, schedules, continue_after_failure, digest)


def load_inference_policy(path: str | Path) -> InferencePolicy:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("Unsupported inference policy schema")
    model = data.get("model")
    maximum = model.get("max_output_tokens") if isinstance(model, dict) else None
    if isinstance(maximum, bool) or not isinstance(maximum, int) or maximum <= 0:
        raise ValueError("Invalid configured model output ceiling")
    stages = data.get("stages")
    if not isinstance(stages, dict) or "default" not in stages:
        raise ValueError("Inference policy needs a default stage")
    schedules: dict[str, tuple[int, ...]] = {}
    for stage, settings in stages.items():
        if not isinstance(stage, str) or not stage or not isinstance(settings, dict):
            raise ValueError("Invalid inference stage")
        values = settings.get("budgets")
        if not isinstance(values, list) or not values:
            raise ValueError(f"{stage} requires a nonempty budget schedule")
        previous = 0
        for value in values:
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not previous < value <= maximum
            ):
                raise ValueError(f"{stage} budgets must increase within model limit")
            previous = value
        schedules[stage] = tuple(values)
    recovery = data.get("recovery", {})
    if not isinstance(recovery, dict):
        raise ValueError("Invalid recovery configuration")
    continue_after_failure = recovery.get("continue_campaign_after_inference_failure", True)
    if not isinstance(continue_after_failure, bool):
        raise ValueError("Invalid recovery flag")
    return _make_policy(maximum, schedules, continue_after_failure)
