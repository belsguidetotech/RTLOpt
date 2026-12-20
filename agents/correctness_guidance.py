"""Advisory, source-bound correctness guidance; never a verification gate."""

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agents.behavioral_contract import (
    BehavioralContract,
    BehavioralInvariant,
    SourceEvidence,
)


def reference_contract(context) -> BehavioralContract:
    """Freeze the actual reference inputs and preservation obligations.

    These are obligations, not claims that particular properties were proved.
    The independent evaluator remains responsible for every gate.
    """
    required = [context.manifest, *context.golden_rtl_files, *context.testbenches]
    required.extend(
        ref for ref in (context.specification, context.constraints, context.workload) if ref
    )
    sources = {}
    for ref in required:
        source = SourceEvidence.capture(ref.path)
        if source.sha256 != ref.sha256:
            raise ValueError(f"Frozen reference changed: {ref.path}")
        sources[source.path] = source
    rtl = tuple(str(Path(ref.path).resolve()) for ref in context.golden_rtl_files)
    spec = (str(Path(context.specification.path).resolve()),) if context.specification else ()
    tests = tuple(str(Path(ref.path).resolve()) for ref in context.testbenches)
    rules = (
        (
            "INTERFACE",
            "interface",
            f"Preserve top-level module {context.top_module}, ports, widths and parameter defaults.",
            rtl,
        ),
        (
            "BEHAVIOR",
            "verification",
            "Preserve all reference behavior under the frozen specification.",
            rtl + spec,
        ),
        (
            "TEMPORAL",
            "clock_reset",
            "Preserve clock, reset, enable, state and cycle latency semantics where present.",
            rtl + spec,
        ),
        (
            "ORACLE",
            "verification",
            "Do not modify the independent testbench or proof reference.",
            rtl + tests,
        ),
    )
    return BehavioralContract(
        sources=tuple(sources.values()),
        invariants=tuple(
            BehavioralInvariant(
                invariant_id=identity,
                category=category,
                statement=statement,
                preservation_requirement=statement,
                evidence_kind="STRUCTURAL",
                evidence_paths=tuple(dict.fromkeys(paths)),
            )
            for identity, category, statement, paths in rules
        ),
    )


def next_attempt_guidance(latest: dict | None) -> dict:
    """Choose evidence-based advisory mode, not an eligibility decision."""
    if latest is None:
        return {"mode": "OPTIMIZE", "reason": "No prior evaluated attempt"}
    stages = latest.get("stages", {})
    formal = latest.get("formal_status")
    if stages.get("functional_simulation") == "FAIL" or formal == "FAIL":
        return {
            "mode": "REPAIR_OR_REGENERATE",
            "reason": (
                "Observed correctness failure; repair within the next normal attempt "
                "or use a verified parent"
            ),
        }
    if stages.get("compilation") == "FAIL":
        return {"mode": "REPAIR_OR_REGENERATE", "reason": "Compilation failed"}
    if formal not in (None, "PROVED"):
        return {
            "mode": "DIAGNOSE_OR_REGENERATE",
            "reason": "Equivalence not established; not necessarily a functional mismatch",
        }
    return {"mode": "OPTIMIZE", "reason": "Use measured/verified history where available"}


class CorrectnessHypothesis(BaseModel):
    """LLM hypothesis validation checks shape and cited obligations, not truth."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    transformation: str = Field(min_length=1, max_length=2000)
    obligation_ids: tuple[str, ...] = Field(min_length=1)
    expected_ppa_effect_unverified: str = Field(min_length=1, max_length=1000)
    correctness_risks: str = Field(min_length=1, max_length=2000)
    verification_plan: str = Field(min_length=1, max_length=2000)


def hypothesis_response_requirements(contract: dict) -> str:
    """State the exact validator contract, including allowed obligation IDs."""
    known = sorted({item["invariant_id"] for item in contract["invariants"]})
    return (
        "Return exactly one JSON object, with no prose or extra keys. "
        "Use these five fields exactly: "
        "transformation (nonempty string, at most 2000 characters); "
        "obligation_ids (nonempty array of unique strings copied exactly from "
        f"{json.dumps(known)}); "
        "expected_ppa_effect_unverified (nonempty string, at most 1000 characters); "
        "correctness_risks (nonempty string, at most 2000 characters, not an array); "
        "verification_plan (nonempty string, at most 2000 characters, not an array). "
        "Do not claim PASS/PROVED or measured PPA."
    )


def validate_hypothesis(response: str, contract: dict) -> str:
    response = response.strip()
    # Accept only a whole JSON object, optionally wrapped in a JSON code fence.
    if response.startswith("```json\n") and response.endswith("\n```"):
        response = response[8:-4].strip()
    try:
        plan = CorrectnessHypothesis.model_validate_json(response)
    except ValidationError as exc:
        # Keep local failure receipts actionable without embedding model content.
        fields = CorrectnessHypothesis.model_fields
        details = []
        for error in exc.errors(include_url=False, include_context=False, include_input=False):
            location = error["loc"]
            field = location[0] if location and location[0] in fields else "<object>"
            details.append(f"{field}: {error['type']}")
        raise ValueError("Hypothesis schema validation failed: " + "; ".join(details)) from exc
    known = {item["invariant_id"] for item in contract["invariants"]}
    if len(set(plan.obligation_ids)) != len(plan.obligation_ids) or not set(
        plan.obligation_ids
    ).issubset(known):
        raise ValueError("Unknown or duplicate behavioral obligation in hypothesis")
    return json.dumps(plan.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
