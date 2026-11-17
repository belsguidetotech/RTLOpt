"""Paper artifacts keep missing and synthetic evidence out of live trial claims."""

import csv
import hashlib
import json
import shutil

import pytest

from research.dac_report import (
    VectorFigure,
    _evidence_rows,
    table,
    recovery_summary,
    trial_summary,
    validate_completed_trial,
    wilson,
)


def trial(**updates):
    return {
        "trial_id": "independent-1",
        "design_id": "counter_12",
        "arm": "physical_feedback",
        "model": "pinned/model",
        "status": "BLOCKED_NOT_EXECUTED",
        "evidence_origin": "NEW_PREREGISTERED_TRIAL",
        "attempts": [],
        "any_verified_ppa_improvement": None,
        **updates,
    }


def test_blocked_trial_has_no_success_or_cost_value():
    row = trial_summary([trial()])[0]
    assert row["planned_trials"] == row["blocked_not_executed"] == 1
    assert row["audited_completed_trials"] == 0
    for key in ("success_at_k", "successes", "model_calls", "median_measured_cost_usd"):
        assert row[key] is None
    assert row["success_at_k_95pct_wilson"] is None


def test_audit_required_before_terminal_trial_enters_denominator():
    assert (
        trial_summary([trial(status="COMPLETED", any_verified_ppa_improvement=True)])[0][
            "audited_completed_trials"
        ]
        == 0
    )
    record = trial(
        status="COMPLETED",
        any_verified_ppa_improvement=True,
        budget_audited=True,
        feedback_lineage_audited=True,
        model_calls=4,
    )
    row = trial_summary([record])[0]
    assert row["success_at_k"] == 1
    assert row["audited_completed_trials"] == 1
    assert 0 < row["success_at_k_95pct_wilson"][0] < 1
    assert (
        trial_summary([{**record, "evidence_origin": "HISTORICAL_PILOT"}])[0][
            "audited_completed_trials"
        ]
        == 0
    )


def test_duplicate_trial_and_replayed_physical_id_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        trial_summary([trial(), trial()])
    with pytest.raises(ValueError, match="Replayed"):
        trial_summary(
            [
                trial(attempts=[{"physical_run_id": "42"}]),
                trial(trial_id="independent-2", attempts=[{"physical_run_id": "42"}]),
            ]
        )


def test_tables_write_explicit_unavailable_and_escaped_latex(tmp_path):
    table(tmp_path, "example", [{"field": "a_b%", "metric": None}], ["field", "metric"])
    with (tmp_path / "example.csv").open() as stream:
        assert list(csv.DictReader(stream)) == [{"field": "a_b%", "metric": "unavailable"}]
    assert r"a\_b\%" in (tmp_path / "example.tex").read_text()


def test_wilson_undefined_for_zero_observations():
    assert wilson(0, 0) is None
    lower, upper = wilson(0, 3)
    assert lower == 0
    assert 0 < upper < 1


@pytest.mark.skipif(shutil.which("gs") is None, reason="Vector PDF export requires Ghostscript")
def test_vector_export_is_reproducible_and_has_real_pdf(tmp_path):
    figure = VectorFigure("Offline measurement", "No synthetic hardware result")
    figure.rect(10, 80, 30, 20)
    figure.save(tmp_path, "result")
    first = hashlib.sha256((tmp_path / "result.pdf").read_bytes()).hexdigest()
    pdf = (tmp_path / "result.pdf").read_bytes()
    assert pdf.startswith(b"%PDF-")
    assert b"/CreationDate" not in pdf
    assert b"/ModDate" not in pdf
    assert b"/ID [" not in pdf
    assert b"xmpMM:DocumentID" not in pdf
    assert "<text" in (tmp_path / "result.svg").read_text()
    figure.save(tmp_path, "result")
    assert hashlib.sha256((tmp_path / "result.pdf").read_bytes()).hexdigest() == first


def test_tampered_raw_verification_log_is_rejected(tmp_path):
    raw = tmp_path / "raw/verification"
    raw.mkdir(parents=True)
    evidence = raw / "compile.log"
    evidence.write_text("original evidence")
    source = {
        "records": [
            {
                "evidence": [
                    {
                        "path": "compile.log",
                        "sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
                    }
                ]
            }
        ],
        "summary": {"coverage": {"T1.C1": {"pass": 1}}},
    }
    (raw / "verification.json").write_text(json.dumps(source))
    assert _evidence_rows(tmp_path, "verification")[0][0]["pass"] == 1
    evidence.write_text("altered")
    with pytest.raises(ValueError, match="tampered"):
        _evidence_rows(tmp_path, "verification")


def test_completed_projection_without_ledger_cannot_forge_audit_flags(tmp_path):
    record = trial(
        status="COMPLETED",
        any_verified_ppa_improvement=True,
        budget_audited=True,
        feedback_lineage_audited=True,
    )
    with pytest.raises(ValueError, match="persisted ledger"):
        validate_completed_trial(tmp_path, record, {"trial_id": record["trial_id"]}, "f" * 64)


def test_completed_trial_rejects_tampered_ledger_artifact(tmp_path):
    from research.trial_executor import TrialStore

    task = {"trial_id": "measured-trial", "max_attempts": 1}
    store = TrialStore(tmp_path, task, "f" * 64)
    artifact = tmp_path / "original.json"
    artifact.write_text("{}")
    store.append(
        "DONE",
        key="1:generate",
        result={"status": "INFERENCE_FAILED"},
        artifacts=store.refs([artifact]),
    )
    record = {"ledger_sha256": hashlib.sha256(store.path.read_bytes()).hexdigest()}
    artifact.write_text("altered")
    with pytest.raises(ValueError, match="tampered"):
        validate_completed_trial(tmp_path, record, task, "f" * 64)


def test_secondary_outcomes_remain_unavailable_for_unexecuted_trials():
    row = trial_summary([trial()])[0]
    for key in (
        "total_tokens",
        "candidate_acceptance_rate",
        "repeated_or_cosmetic_candidates",
        "observed_execution_wall_seconds",
        "area_median_relative_change_pct",
        "fmax_median_relative_change_pct",
        "power_median_relative_change_pct",
    ):
        assert row[key] is None
    assert "per_consumed_attempt" in row["candidate_acceptance_rate_definition"]


def test_recovery_table_separates_completed_rejected_blocked_and_recomputed_evidence():
    def episode(strategy, repetition, status, integrity):
        return {
            "fault": "tampered_evidence",
            "strategy": strategy,
            "repetition": repetition,
            "synthetic": True,
            "terminal_status": status,
            "completion": status in {"COMPLETE_SYNTHETIC_WORKLOAD", "CORRECTNESS_REJECTED"},
            "evidence_integrity": integrity,
            "recovery_wall_seconds": 0.012,
            "duplicated_local_gate_calls": 0,
            "duplicated_physical_dispatches": 0,
            "wasted_calls": 0,
        }

    rows = [
        episode("stateful", 1, "BLOCKED", "REJECTED_TAMPERED"),
        episode("stateless", 1, "COMPLETE_SYNTHETIC_WORKLOAD", "NEW_EVIDENCE_AFTER_DISCARD"),
        episode("stateful", 2, "CORRECTNESS_REJECTED", "VALIDATED"),
    ]
    results = {row["strategy"]: row for row in recovery_summary(rows)}
    assert results["stateful"]["completed_workloads"] == 0
    assert results["stateful"]["correctness_rejections"] == 1
    assert results["stateful"]["safety_blocks"] == 1
    assert results["stateless"]["completed_workloads"] == 1
    assert results["stateless"]["safety_blocks"] == 0
    assert results["stateless"]["recomputed_after_evidence_discard"] == 1
    assert results["stateless"]["evidence_integrity"] == "NEW_EVIDENCE_AFTER_DISCARD"


def test_recovery_table_refuses_contradictory_completed_flag():
    with pytest.raises(ValueError, match="completion contradicts"):
        recovery_summary(
            [
                {
                    "fault": "tampered_evidence",
                    "strategy": "stateful",
                    "repetition": 1,
                    "synthetic": True,
                    "terminal_status": "BLOCKED",
                    "completion": True,
                }
            ]
        )
