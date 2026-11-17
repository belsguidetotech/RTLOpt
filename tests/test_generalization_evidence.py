"""Experiment D reconciliation rejects ambiguous identities and altered sources."""

import hashlib
import json
import shutil

import pytest

from research.benchmark_harness import _canonical, _hash
from research.generalization_evidence import load_bundles, observations, reconcile
from research.generalization_table import build_table_v, validate_trial_projection
from research.trial_executor import TrialStore
from tests.test_generalization_table import frozen_schedule, readiness, record


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def bundle(tmp_path):
    schedule = frozen_schedule()
    root = tmp_path / "job"
    frozen = root / "manifests/pilot_schedule.json"
    write(frozen, schedule)
    plan = root / "manifests/plan.toml"
    plan.write_text("# Synthetic test fixture, not an experiment result\n")
    files = {"fixture.py": "a" * 64}
    write(
        root / "manifests/preregistration.json",
        {
            "schedule_sha256": hashlib.sha256(frozen.read_bytes()).hexdigest(),
            "plan_sha256": hashlib.sha256(plan.read_bytes()).hexdigest(),
            "source": {
                "commit": "b" * 40,
                "files_sha256": files,
                "tree_sha256": _hash(_canonical(files)),
            },
        },
    )
    write(root / "manifests/readiness.json", readiness())
    for seed in (11, 23):
        write(root / "trials" / f"trial-{seed}.json", record(seed))
    return schedule, root


def test_reconcile_selects_only_assigned_design_and_hashes_inventory(tmp_path):
    schedule, root = bundle(tmp_path)
    records, ready, roots, sources = load_bundles(schedule, {"counter_12": root})
    assert len(records) == 2
    assert ready == readiness()
    assert set(roots) == {"trial-11", "trial-23"}
    assert all(len(item["sha256"]) == 64 for item in sources)


@pytest.mark.parametrize("mutation", ["plan", "schedule", "source", "lock", "symlink"])
def test_reconcile_refuses_tampered_or_active_bundles(tmp_path, mutation):
    schedule, root = bundle(tmp_path)
    if mutation == "plan":
        (root / "manifests/plan.toml").write_text("changed")
    elif mutation == "schedule":
        write(root / "manifests/pilot_schedule.json", {**schedule, "tasks": []})
    elif mutation == "source":
        p = root / "manifests/preregistration.json"
        obj = json.loads(p.read_text())
        obj["source"]["tree_sha256"] = "f" * 64
        write(p, obj)
    elif mutation == "lock":
        (root / "execution.lock").touch()
    else:
        (root / "alias").symlink_to(root / "manifests/plan.toml")
    with pytest.raises(ValueError):
        load_bundles(schedule, {"counter_12": root})


def test_frozen_job_timestamps_may_differ(tmp_path):
    schedule, root = bundle(tmp_path)
    common = {**schedule, "created_at_utc": "later collection time"}
    records, _, _, _ = load_bundles(common, {"counter_12": root})
    assert len(records) == 2


def test_missing_design_bundle_is_an_error(tmp_path):
    schedule, _ = bundle(tmp_path)
    with pytest.raises(ValueError, match="one bundle per frozen design"):
        load_bundles(schedule, {})


def test_historical_case_study_cannot_enter_table_v():
    with pytest.raises(ValueError, match="Historical or synthetic"):
        build_table_v(
            schedule=frozen_schedule(),
            readiness=readiness(),
            records=[record(11, evidence_origin="HISTORICAL_CASE_STUDY")],
        )


def test_blocked_or_incomplete_records_supply_no_measurements():
    for status in ("BLOCKED_NOT_EXECUTED", "INCOMPLETE"):
        assert observations([record(11, status=status)]) == ([], [])


def test_completed_projection_cannot_invent_local_verdicts(tmp_path):
    task = {"trial_id": "test", "arm": "single_shot"}
    store = TrialStore(tmp_path, task, "f" * 64)
    store.append("INTENT", key="1:generate")
    store.append("DONE", key="1:generate", result={"status": "INFERENCE_FAILED"})
    with pytest.raises(ValueError, match="no evaluation receipt"):
        validate_trial_projection(
            tmp_path,
            {"attempts": [{"attempt": 1, "formal_status": "PROVED"}]},
            task,
            "f" * 64,
        )


def test_completed_projection_cannot_invent_execution_time(tmp_path):
    task = {"trial_id": "test", "arm": "single_shot"}
    store = TrialStore(tmp_path, task, "f" * 64)
    store.append("INTENT", key="1:generate")
    store.append("DONE", key="1:generate", result={"status": "INFERENCE_FAILED"})
    with pytest.raises(ValueError, match="accounting differs|eligibility/success"):
        validate_trial_projection(
            tmp_path,
            {"attempts": [{"attempt": 1}], "observed_execution_wall_seconds": 123},
            task,
            "f" * 64,
        )


@pytest.mark.skipif(shutil.which("gs") is None, reason="Vector PDF export needs Ghostscript")
def test_no_spend_export_has_unavailable_figures_and_source_bindings(tmp_path):
    schedule, root = bundle(tmp_path)
    path = tmp_path / "schedule.json"
    write(path, schedule)
    output = tmp_path / "collected"
    rows = reconcile(schedule_path=path, bundles={"counter_12": root}, output_dir=output)
    assert rows[0]["success_at_k"] is None
    assert "unavailable" in (output / "figure_d_success_at_k.svg").read_text()
    assert (
        "No independently verified" in (output / "figure_d_trajectories_counter_12.svg").read_text()
    )
    assert (output / "figure_d_success_at_k.pdf").read_bytes().startswith(b"%PDF-")
    manifest = json.loads((output / "table5_inputs.json").read_text())
    bindings = json.loads((output / "figure_sources.json").read_text())
    assert manifest["audited_completed_trials"] == 0
    assert manifest["historical_case_studies_included"] is False
    assert (
        bindings["table5_inputs_sha256"]
        == hashlib.sha256((output / "table5_inputs.json").read_bytes()).hexdigest()
    )
    for artifact in bindings["artifacts"]:
        assert (
            artifact["sha256"]
            == hashlib.sha256((output / artifact["path"]).read_bytes()).hexdigest()
        )
    with pytest.raises(FileExistsError):
        reconcile(schedule_path=path, bundles={"counter_12": root}, output_dir=output)


def two_bundles(tmp_path):
    schedule, first = bundle(tmp_path / "first")
    _, second = bundle(tmp_path / "second")
    schedule["tasks"] += [
        {**task, "trial_id": task["trial_id"] + "-mac", "design_id": "rtlopt_mac"}
        for task in list(schedule["tasks"])
    ]
    for root in (first, second):
        frozen = root / "manifests/pilot_schedule.json"
        write(frozen, schedule)
        p = root / "manifests/preregistration.json"
        preregistration = json.loads(p.read_text())
        preregistration["schedule_sha256"] = hashlib.sha256(frozen.read_bytes()).hexdigest()
        write(p, preregistration)
        write(
            root / "manifests/readiness.json",
            {
                "designs": [
                    *readiness()["designs"],
                    {"design_id": "rtlopt_mac", "status": "BLOCKED", "blockers": []},
                ]
            },
        )
        for seed in (11, 23):
            write(
                root / "trials" / f"trial-{seed}-mac.json",
                {**record(seed), "trial_id": f"trial-{seed}-mac", "design_id": "rtlopt_mac"},
            )
    return schedule, {"counter_12": first, "rtlopt_mac": second}


def test_separate_job_reconciliation_filters_duplicate_blocked_projections(tmp_path):
    schedule, bundles = two_bundles(tmp_path)
    records, _, _, _ = load_bundles(schedule, bundles)
    assert len(records) == 4
    assert len({record["trial_id"] for record in records}) == 4


def test_separate_jobs_with_different_source_revisions_are_rejected(tmp_path):
    schedule, bundles = two_bundles(tmp_path)
    path = bundles["rtlopt_mac"] / "manifests/preregistration.json"
    preregistration = json.loads(path.read_text())
    preregistration["source"]["commit"] = "c" * 40
    write(path, preregistration)
    with pytest.raises(ValueError, match="different frozen plan or implementation"):
        load_bundles(schedule, bundles)


def test_hidden_duplicate_physical_receipts_in_incomplete_trials_are_rejected(tmp_path):
    schedule, bundles = two_bundles(tmp_path)
    for design, root in bundles.items():
        task = next(task for task in schedule["tasks"] if task["design_id"] == design)
        store = TrialStore(root, task, schedule["input_fingerprint_sha256"])
        store.append("DONE", key="1:physical", result={"run_id": 123})
    with pytest.raises(ValueError, match="Duplicate or invalid physical run"):
        load_bundles(schedule, bundles)


def test_job_that_executes_other_design_is_rejected(tmp_path):
    schedule, bundles = two_bundles(tmp_path)
    path = bundles["counter_12"] / "trials/trial-11-mac.json"
    obj = json.loads(path.read_text())
    obj["status"] = "INCOMPLETE"
    write(path, obj)
    with pytest.raises(ValueError, match="executed another design"):
        load_bundles(schedule, bundles)


def completed_failure_fixture(tmp_path):
    from research.trial_executor import usage

    schedule = frozen_schedule()
    task = schedule["tasks"][0]
    task.update(
        max_attempts=2,
        max_physical_runs_for_scoring=2,
        max_eda_wall_seconds=5400,
        max_model_calls=8,
        max_total_tokens=96000,
    )
    store = TrialStore(tmp_path, task, schedule["input_fingerprint_sha256"])
    attempts = []
    for number in (1, 2):
        store.append("WALL_RESERVED", key=f"{number}:generate", seconds=10)
        store.append("INTENT", key=f"{number}:generate")
        store.reserve_call(prompt_bytes=10, max_tokens=100)
        store.append(
            "MODEL_CALL_FINISHED", number=number, usage={"prompt_tokens": 4, "completion_tokens": 2}
        )
        store.append("DONE", key=f"{number}:generate", result={"status": "INFERENCE_FAILED"})
        store.append("STAGE_OBSERVED", key=f"{number}:generate", elapsed_seconds=1)
        attempts.append(
            {"attempt": number, "generation_status": "INFERENCE_FAILED", "physical_selection": None}
        )
    completed = record(
        11,
        status="COMPLETED",
        attempts=attempts,
        ledger_sha256=hashlib.sha256(store.path.read_bytes()).hexdigest(),
        attempts_consumed=2,
        physical_runs_reserved=0,
        physical_scoring_runs=0,
        reserved_execution_wall_seconds=20,
        observed_execution_wall_seconds=2,
        budget_audited=True,
        feedback_lineage_audited=True,
        confirmatory_eligible=True,
        any_verified_ppa_improvement=False,
        **{key: value for key, value in usage(store).items() if key != "budget_audited"},
    )
    return schedule, completed


def test_audited_generation_failure_counts_as_completed_zero_success(tmp_path):
    schedule, completed = completed_failure_fixture(tmp_path)
    row = build_table_v(
        schedule=schedule,
        readiness=readiness(),
        records=[completed, record(23)],
        results_dir=tmp_path,
    )[0]
    assert row["audited_completed_trials"] == 1
    assert row["blocked_not_executed"] == 1
    assert row["success_at_k"] == 0
    assert row["total_tokens"] == 12
    assert row["measured_cost_usd"] is None


@pytest.mark.parametrize(
    "mutation",
    [
        "eligibility",
        "success",
        "physical_count",
        "cost",
        "feedback",
        "hidden_physical",
        "unresolved",
    ],
)
def test_completed_trial_projection_cannot_override_ledger(tmp_path, mutation):
    schedule, completed = completed_failure_fixture(tmp_path)
    if mutation == "eligibility":
        completed["confirmatory_eligible"] = False
        completed["any_verified_ppa_improvement"] = True
    elif mutation == "success":
        completed["any_verified_ppa_improvement"] = True
    elif mutation == "physical_count":
        completed["physical_scoring_runs"] = 999
    elif mutation == "cost":
        completed["measured_cost_usd"] = 12345
    elif mutation == "feedback":
        completed["attempts"][1]["feedback_source"] = {"path": "fake", "sha256": "a" * 64}
    else:
        store = TrialStore(tmp_path, schedule["tasks"][0], schedule["input_fingerprint_sha256"])
        store.append("INTENT", key="1:physical")
        if mutation == "hidden_physical":
            store.append(
                "DONE",
                key="1:physical",
                result={"run_id": 123, "physical_selection": "IMPROVEMENT"},
            )
        completed["ledger_sha256"] = hashlib.sha256(store.path.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        build_table_v(
            schedule=schedule, readiness=readiness(), records=[completed], results_dir=tmp_path
        )


@pytest.mark.parametrize("arm", ["local_feedback", "physical_feedback"])
def test_terminal_attempt_does_not_require_unused_reflection(tmp_path, arm):
    """Temporary synthetic receipts exercise bounded reporting, not PPA claims."""
    from research.trial_runtime import execute_trial
    from tests.test_trial_executor import ORIGIN, SyntheticOperations, task

    planned = task(
        arm=arm, max_attempts=1, max_physical_runs_for_scoring=1, learner_model="fixture-only"
    )
    store = TrialStore(tmp_path / "results", planned, "b" * 64)
    operations = SyntheticOperations(tmp_path, store)
    result = execute_trial(store, operations, origin=ORIGIN)
    assert result["status"] == "COMPLETED", result["blockers"]
    assert not any(e["payload"].get("key", "").startswith("1:reflect") for e in store.events)
    validate_trial_projection(store.root, result, planned, "b" * 64)


@pytest.mark.parametrize("arm", ["local_feedback", "physical_feedback"])
def test_nonterminal_attempt_still_requires_feedback_reflection(tmp_path, arm):
    from research.trial_runtime import execute_trial
    from tests.test_trial_executor import ORIGIN, SyntheticOperations, task

    planned = task(arm=arm, learner_model="fixture-only")
    store = TrialStore(tmp_path / "results", planned, "b" * 64)
    operations = SyntheticOperations(tmp_path, store)
    result = execute_trial(store, operations, origin=ORIGIN)
    assert result["status"] == "COMPLETED", result["blockers"]
    with pytest.raises(ValueError, match="lacks learner-model receipt"):
        validate_trial_projection(store.root, result, planned, "b" * 64)
