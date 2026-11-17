"""Production recovery state machine under synthetic, offline fault workloads."""

import json

import pytest

from research.recovery_experiment import FAULTS, STRATEGIES, run_case, run_experiment


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_bounded_fault_workload_is_offline_and_accounted(fault, strategy, tmp_path, monkeypatch):
    def prohibit_subprocess(*args, **kwargs):
        raise AssertionError("Synthetic recovery must not call a shell, model or remote service")

    monkeypatch.setattr("subprocess.run", prohibit_subprocess)
    result = run_case(fault, strategy, tmp_path / "case")
    assert result["synthetic"] is True
    assert result["fault_injected"] is True
    assert (
        result["real_model_calls"] == result["real_eda_runs"] == result["real_physical_runs"] == 0
    )
    assert 0 <= result["recovery_wall_seconds"]
    assert 1 <= result["observed_counts"]["model_call"] <= 2
    assert result["observed_counts"].get("physical_dispatch", 0) <= 2
    assert str(tmp_path) not in json.dumps(result)
    if fault.endswith("failure") and fault not in {"model_failure"}:
        assert result["terminal_status"] == "CORRECTNESS_REJECTED"
        assert result["observed_counts"].get("physical_dispatch", 0) == 0
    if strategy == "stateful":
        assert result["duplicated_eda_work"] == 0


@pytest.mark.parametrize(
    "fault", ("interrupted_physical", "ambiguous_dispatch", "restart_after_download")
)
def test_resumed_state_machine_avoids_redispatch_and_wasted_generation(fault, tmp_path):
    stateful = run_case(fault, "stateful", tmp_path / "stateful")
    stateless = run_case(fault, "stateless", tmp_path / "stateless")
    assert stateful["completion"] and stateless["completion"]
    assert stateful["duplicated_physical_dispatches"] == 0
    assert stateless["duplicated_physical_dispatches"] == 1
    assert stateful["wasted_calls"] == 0
    assert stateless["wasted_calls"] == 1
    assert stateful["checkpoint_after_recovery"]["stage"] == "ATTACHED"
    if fault == "ambiguous_dispatch":
        assert stateful["checkpoint_before_recovery"]["stage"] == "DISPATCH_INTENT"
        assert stateful["explicit_adoption_required"] is True


@pytest.mark.parametrize("fault", ("missing_evidence", "tampered_evidence"))
def test_corrupt_evidence_is_rejected_without_replacing_original_work(fault, tmp_path):
    stateful = run_case(fault, "stateful", tmp_path / "stateful")
    stateless = run_case(fault, "stateless", tmp_path / "stateless")
    assert not stateful["completion"]
    assert stateful["evidence_integrity"] == (
        "REJECTED_MISSING" if fault == "missing_evidence" else "REJECTED_TAMPERED"
    )
    assert stateless["completion"]
    assert stateless["evidence_integrity"] == "NEW_EVIDENCE_AFTER_DISCARD"
    assert stateless["duplicated_physical_dispatches"] == 1


def test_partial_synthesis_remains_honestly_blocked(tmp_path):
    stateful = run_case("interrupted_synthesis", "stateful", tmp_path / "stateful")
    stateless = run_case("interrupted_synthesis", "stateless", tmp_path / "stateless")
    assert stateful["terminal_status"] == "BLOCKED_PARTIAL_EVIDENCE"
    assert stateful["completion"] is False
    assert "Partial verification folder" in stateful["recovery_error"]
    assert stateless["completion"] is True
    assert stateless["duplicated_local_gate_calls"] == 4


def test_synthetic_evidence_is_immutable_and_has_code_hashes(tmp_path):
    output = tmp_path / "recovery.json"
    report = run_experiment(output, repetitions=1)
    assert report["kind"] == "SYNTHETIC_RECOVERY_MICROBENCHMARK"
    assert len(report["rows"]) == len(FAULTS) * len(STRATEGIES)
    assert json.loads(output.read_text()) == report
    assert all(len(digest) == 64 for digest in report["source_hashes"].values())
    assert len({(r["fault"], r["strategy"], r["repetition"]) for r in report["rows"]}) == 22
    with pytest.raises(FileExistsError, match="immutable"):
        run_experiment(output, repetitions=1)


def test_microbenchmark_has_bounded_repetitions_and_known_conditions(tmp_path):
    with pytest.raises(ValueError, match="repetitions"):
        run_experiment(tmp_path / "never-created.json", repetitions=0)
    with pytest.raises(ValueError, match="Unknown"):
        run_case("unbounded-failure", "stateful", tmp_path)
    assert not (tmp_path / "never-created.json").exists()
