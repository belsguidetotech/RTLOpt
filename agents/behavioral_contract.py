"""Evidence-bound behavioral contracts for RTL optimization."""

from __future__ import annotations

import hashlib
import json
from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EvidenceKind(str, Enum):
    STRUCTURAL = "STRUCTURAL"
    SPECIFIED = "SPECIFIED"
    SIMULATION_TESTED = "SIMULATION_TESTED"
    FORMALLY_PROVED = "FORMALLY_PROVED"
    INFERRED_UNVERIFIED = "INFERRED_UNVERIFIED"


class ContractCategory(str, Enum):
    INTERFACE = "interface"
    CLOCK_RESET = "clock_reset"
    LATENCY = "latency"
    STATE = "state"
    ENABLE_HOLD = "enable_hold"
    ARITHMETIC = "arithmetic"
    PROTOCOL = "protocol"
    DATA_INTEGRITY = "data_integrity"
    PARAMETER = "parameter"
    VERIFICATION = "verification"


def file_digest(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class SourceEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def capture(cls, path: str | Path) -> SourceEvidence:
        source = Path(path).resolve()
        return cls(path=str(source), sha256=file_digest(source))

    def validate_current(self) -> None:
        if file_digest(self.path) != self.sha256:
            raise ValueError(f"Stale behavioral evidence: {self.path}")


class BehavioralInvariant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    invariant_id: str = Field(min_length=1)
    category: ContractCategory
    statement: str = Field(min_length=1, max_length=4000)
    evidence_kind: EvidenceKind
    evidence_paths: tuple[str, ...] = ()
    preservation_requirement: str = Field(min_length=1, max_length=4000)


class BehavioralContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    sources: tuple[SourceEvidence, ...] = Field(min_length=1)
    invariants: tuple[BehavioralInvariant, ...] = ()
    analysis_status: Literal["STRUCTURAL_ONLY", "LLM_ANALYZED"] = "STRUCTURAL_ONLY"

    @model_validator(mode="after")
    def validate_inventory(self) -> BehavioralContract:
        paths = [source.path for source in self.sources]
        if len(paths) != len(set(paths)):
            raise ValueError("Duplicate source evidence")

        ids = [item.invariant_id for item in self.invariants]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate invariant identity")

        for item in self.invariants:
            if not set(item.evidence_paths).issubset(paths):
                raise ValueError("Unknown invariant evidence")

        return self

    def validate_current(self) -> None:
        for source in self.sources:
            source.validate_current()

    def canonical_json(self) -> str:
        return json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()

    def save(self, path: str | Path) -> None:
        self.validate_current()
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as handle:
            handle.write(self.canonical_json() + "\n")

    @classmethod
    def load(cls, path: str | Path) -> BehavioralContract:
        contract = cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
        contract.validate_current()
        return contract


def accept_llm_analysis(
    sources: tuple[SourceEvidence, ...],
    response: str,
) -> BehavioralContract:
    """LLM statements are hypotheses, never proof certificates."""
    payload = json.loads(response)

    if not isinstance(payload, list):
        raise ValueError("Expected a JSON list of invariants")

    invariants = []

    for raw in payload:
        item = BehavioralInvariant.model_validate(raw)

        if item.evidence_kind != EvidenceKind.INFERRED_UNVERIFIED:
            raise ValueError("LLM analysis cannot establish verified evidence")

        invariants.append(item)

    contract = BehavioralContract(
        sources=sources,
        invariants=tuple(invariants),
        analysis_status="LLM_ANALYZED",
    )
    contract.validate_current()
    return contract
