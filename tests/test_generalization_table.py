"""Table V is an evidence adapter, never an imputer of unexecuted trials."""

import hashlib
import json

import pytest

from research.generalization_table import build_table_v, export, validate_schedule


def frozen_schedule():
    immutable = {"designs": ["counter_12"], "seeds": [11, 23]}
    fingerprint = hashlib.sha256(
        json.dumps(immutable, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "kind": "RTLOPT_RESEARCH_SCHEDULE",
        "input_fingerprint_sha256": fingerprint,
        "immutable_inputs": immutable,
        "tasks": [
            {
                "trial_id": f"trial-{seed}",
                "design_id": "counter_12",
                "arm": "single_shot",
                "model": "frozen-model",
                "seed_requested": seed,
                "split": "pilot",
            }
            for seed in (11, 23)
        ],
    }


def readiness():
    return {
        "designs": [
            {
                "design_id": "counter_12",
                "status": "BLOCKED",
                "blockers": ["MISSING_AUTHORIZED_FROZEN_BASELINE"],
            }
        ]
    }


def record(seed, **changes):
    return {
        "trial_id": f"trial-{seed}",
        "design_id": "counter_12",
        "arm": "single_shot",
        "model": "frozen-model",
        "seed_requested": seed,
        "status": "BLOCKED_NOT_EXECUTED",
        "evidence_origin": "NEW_PREREGISTERED_TRIAL",
        "attempts": [],
        **changes,
    }


def test_missing_generalization_trials_are_not_failed_trials():
    row = build_table_v(
        schedule=frozen_schedule(), readiness=readiness(), records=[]
    )[0]
    assert row["planned_trials"] == 2
    assert row["audited_completed_trials"] == 0
    assert row["missing_trial_records"] == 2
    assert row["success_at_k"] is None
    assert row["measured_cost_usd"] is None
    assert row["evidence_status"] == "NO_AUDITED_OBSERVATIONS"
    assert row["offline_readiness"] == "BLOCKED"


def test_blocked_record_not_counted_in_denominator():
    row = build_table_v(
        schedule=frozen_schedule(), readiness=readiness(), records=[record(11)]
    )[0]
    assert row["missing_trial_records"] == 1
    assert row["blocked_not_executed"] == 1
    assert row["success_at_k"] is None


@pytest.mark.parametrize("mutate", ["id", "seed", "duplicate"])
def test_reject_mismatched_or_duplicated_trial_identity(mutate):
    r = record(11)
    if mutate == "id":
        r["trial_id"] = "outsider"
    elif mutate == "seed":
        r["seed_requested"] = 99
    records = [r, r] if mutate == "duplicate" else [r]
    with pytest.raises(ValueError, match="Trial|Duplicate"):
        build_table_v(schedule=frozen_schedule(), readiness=readiness(), records=records)


def test_reject_complete_projection_without_hash_bound_ledger():
    with pytest.raises(ValueError, match="authoritative ledger"):
        build_table_v(
            schedule=frozen_schedule(),
            readiness=readiness(),
            records=[record(11, status="COMPLETED", any_verified_ppa_improvement=True)],
        )


def test_tampered_frozen_schedule_rejected():
    schedule = frozen_schedule()
    schedule["immutable_inputs"]["seeds"].append(37)
    with pytest.raises(ValueError, match="fingerprint"):
        validate_schedule(schedule)


def test_table_v_new_output_and_hashed_inputs(tmp_path):
    schedule_path = tmp_path / "schedule.json"
    readiness_path = tmp_path / "readiness.json"
    schedule_path.write_text(json.dumps(frozen_schedule()))
    readiness_path.write_text(json.dumps(readiness()))
    output = tmp_path / "generated"
    rows = export(
        schedule_path=schedule_path,
        readiness_path=readiness_path,
        output_dir=output,
    )
    assert rows[0]["success_at_k"] is None
    csv_data = (output / "table5_cross_design_generalization.csv").read_text()
    assert "unavailable" in csv_data
    assert "NO_AUDITED_OBSERVATIONS" in csv_data
    assert "\\begin{tabular}" in (
        output / "table5_cross_design_generalization.tex"
    ).read_text()
    manifest = json.loads((output / "table5_inputs.json").read_text())
    assert manifest["planned_trials"] == 2
    assert manifest["audited_completed_trials"] == 0
    assert manifest["sources"][0]["sha256"] == hashlib.sha256(
        schedule_path.read_bytes()
    ).hexdigest()
    with pytest.raises(FileExistsError):
        export(
            schedule_path=schedule_path,
            readiness_path=readiness_path,
            output_dir=output,
        )
