"""Fail-closed per-design inference spending guard for serialized Study D jobs.

Each design owns a non-transferable quarter of the approved inference budget;
the matrix is serialized, so no other job can spend against this allocation.
Failed/ambiguous calls retain their entire preflight reservation.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from research.benchmark_harness import _canonical, _hash


class SpendLimitError(ValueError):
    """The design's approved inference allocation cannot admit a model request."""


class DesignSpendGuard:
    def __init__(self, root: Path, *, cap_usd: float, pricing: dict):
        self.root = Path(root)
        if type(cap_usd) not in (float, int) or not math.isfinite(cap_usd) or cap_usd <= 0:
            raise SpendLimitError("Invalid design inference cap")
        self.cap_usd = float(cap_usd)
        self.pricing = pricing
        for key in (
            "input_usd_per_million",
            "output_usd_per_million",
            "learner_input_usd_per_million",
            "learner_output_usd_per_million",
        ):
            value = pricing.get(key)
            if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
                raise SpendLimitError("Missing verified provider price")

    def reservation(self, role: str, prompt_bytes: int, max_tokens: int) -> float:
        if role not in ("designer", "learner") or prompt_bytes < 0 or max_tokens <= 0:
            raise SpendLimitError("Invalid model call request")
        prefix = "learner_" if role == "learner" else ""
        # UTF-8 bytes upper-bound encoded prompt tokens, plus framing margin.
        return (
            (prompt_bytes + 1024) * self.pricing[prefix + "input_usd_per_million"]
            + max_tokens * self.pricing[prefix + "output_usd_per_million"]
        ) / 1_000_000

    def committed(self) -> float:
        """Count every reserved call and release unused funds only on audited cost."""
        total = 0.0
        base = self.root / "raw" / "executor"
        for ledger in sorted(base.glob("*/events.jsonl")):
            if ledger.is_symlink():
                raise SpendLimitError("Symlinked spending ledger")
            booked = {}
            settled = {}
            previous = None
            for expected_seq, line in enumerate(
                ledger.read_text(encoding="utf-8").splitlines(), 1
            ):
                event = json.loads(line)
                digest = event.pop("sha256")
                if (
                    digest != _hash(_canonical(event))
                    or event["previous_sha256"] != previous
                    or event["seq"] != expected_seq
                    or event["trial_id"] != ledger.parent.name
                ):
                    raise SpendLimitError("Corrupt model spending ledger")
                previous = digest
                payload = event["payload"]
                if event["event"] == "MODEL_CALL_RESERVED":
                    number = payload["number"]
                    amount = payload.get("reserved_cost_usd")
                    if (
                        number in booked
                        or type(amount) not in (float, int)
                        or not math.isfinite(amount)
                        or amount < 0
                    ):
                        raise SpendLimitError("Unpriced or duplicate call reservation")
                    booked[number] = float(amount)
                elif event["event"] == "MODEL_CALL_FINISHED":
                    number = payload["number"]
                    if number in settled:
                        raise SpendLimitError("Duplicate completed model call")
                    settled[number] = payload
            if not set(settled).issubset(booked):
                raise SpendLimitError("Unreserved provider cost receipt")
            for number, reserved in booked.items():
                receipt = settled.get(number)
                amount = receipt.get("cost_usd") if receipt else None
                basis = receipt.get("cost_basis") if receipt else None
                if (
                    basis == "PROVIDER_REPORTED_USAGE_COST_USD"
                    and type(amount) in (float, int)
                    and math.isfinite(amount)
                    and amount >= 0
                ):
                    total += float(amount)
                else:
                    total += reserved
        return total

    def check(self, amount: float) -> None:
        if self.committed() + amount > self.cap_usd + 1e-9:
            raise SpendLimitError("DESIGN_INFERENCE_COST_CAP_EXHAUSTED")
