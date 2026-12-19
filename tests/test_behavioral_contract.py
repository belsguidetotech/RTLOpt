import json

import pytest

from agents.behavioral_contract import (
    BehavioralContract,
    SourceEvidence,
    accept_llm_analysis,
)


@pytest.fixture
def evidence(tmp_path):
    source = tmp_path / "golden.v"
    source.write_text("module golden; endmodule\n")
    return SourceEvidence.capture(source)


def invariant(evidence):
    return {
        "invariant_id": "INV-001",
        "category": "interface",
        "statement": "Preserve the module interface.",
        "evidence_kind": "INFERRED_UNVERIFIED",
        "evidence_paths": [evidence.path],
        "preservation_requirement": "Do not change ports.",
    }


def test_contract_round_trip(evidence, tmp_path):
    contract = accept_llm_analysis((evidence,), json.dumps([invariant(evidence)]))
    path = tmp_path / "behavioral_contract.json"
    contract.save(path)
    loaded = BehavioralContract.load(path)

    assert loaded == contract
    assert loaded.sha256 == contract.sha256


def test_stale_reference_rejected(evidence, tmp_path):
    contract = BehavioralContract(sources=(evidence,))
    path = tmp_path / "contract.json"
    contract.save(path)

    from pathlib import Path

    Path(evidence.path).write_text("changed")

    with pytest.raises(ValueError, match="Stale"):
        BehavioralContract.load(path)


@pytest.mark.parametrize(
    "kind",
    [
        "FORMALLY_PROVED",
        "SIMULATION_TESTED",
        "STRUCTURAL",
        "SPECIFIED",
    ],
)
def test_llm_cannot_claim_verified_evidence(evidence, kind):
    item = invariant(evidence)
    item["evidence_kind"] = kind

    with pytest.raises(ValueError, match="cannot establish"):
        accept_llm_analysis((evidence,), json.dumps([item]))


def test_unknown_evidence_rejected(evidence):
    item = invariant(evidence)
    item["evidence_paths"] = ["unknown.v"]

    with pytest.raises(ValueError, match="Unknown"):
        accept_llm_analysis((evidence,), json.dumps([item]))


def test_duplicate_invariants_rejected(evidence):
    item = invariant(evidence)

    with pytest.raises(ValueError, match="Duplicate"):
        accept_llm_analysis((evidence,), json.dumps([item, item]))


def test_duplicate_sources_rejected(evidence):
    with pytest.raises(ValueError, match="Duplicate"):
        BehavioralContract(sources=(evidence, evidence))


def test_contract_cannot_overwrite(evidence, tmp_path):
    contract = BehavioralContract(sources=(evidence,))
    path = tmp_path / "contract.json"
    contract.save(path)

    with pytest.raises(FileExistsError):
        contract.save(path)


def test_invalid_response_rejected(evidence):
    with pytest.raises(ValueError):
        accept_llm_analysis((evidence,), "{}")
