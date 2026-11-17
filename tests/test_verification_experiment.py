"""Authoritative mutation coverage cannot silently claim absent formal evidence."""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from research.verification_experiment import (
    CHECKS,
    PROTOCOL,
    PROTOCOL_PATH,
    PROTOCOL_STATUS,
    STATUS_VOCABULARY,
    _formal_check,
    mutation_cases,
    pareto_check,
    run_experiment,
)


def test_authoritative_protocol_is_complete_and_has_stable_check_ids():
    assert PROTOCOL_STATUS == "USER_SUPPLIED_AUTHORITATIVE_MAPPING"
    assert len(CHECKS) == 14
    assert len({family for _, family in CHECKS}) == 8
    assert len({name for name, _ in CHECKS}) == 14
    assert [name for name, _ in CHECKS] == [
        "T1.C1",
        "T2.C2",
        "T2.C3",
        "T3.C4",
        "T3.C5",
        "T4.C6",
        "T5.C7",
        "T5.C8",
        "T6.C9",
        "T6.C10",
        "T7.C11",
        "T7.C12",
        "T8.C13",
        "T8.C14",
    ]
    assert [family["name"] for family in PROTOCOL["families"]] == [
        "Design understanding and validation",
        "RTL quality and repair",
        "Functional verification",
        "Formal verification",
        "Synthesis optimization",
        "Timing and physical optimization",
        "Power and energy optimization",
        "Design-space exploration",
    ]
    assert [check["name"] for family in PROTOCOL["families"] for check in family["checks"]] == [
        "Specification, interface, constraint, and provenance integrity",
        "Compilation and elaboration",
        "Lint and code quality",
        "Functional simulation",
        "Assertions and coverage",
        "Formal equivalence",
        "Synthesis feasibility",
        "Technology-mapped area",
        "Static timing analysis",
        "Physical implementation and design-rule checks",
        "Power estimation",
        "Activity-based energy measurement",
        "Runtime and resource budget",
        "Verified Pareto improvement",
    ]
    for family in PROTOCOL["families"]:
        for check in family["checks"]:
            assert all(
                check.get(key)
                for key in (
                    "id",
                    "name",
                    "tool",
                    "input_artifacts",
                    "execution_command",
                    "expected_evidence",
                    "pass_criteria",
                    "fail_criteria",
                    "current_implementation",
                )
            )


def test_mutants_are_distinct_and_have_constructive_fault_labels():
    cases = mutation_cases(Path.cwd())
    assert len(cases) == 8
    assert len({hashlib.sha256(c["source"].encode()).hexdigest() for c in cases}) == 8
    assert sum(c["known_faulty"] for c in cases) == 6
    rare = next(c for c in cases if c["case_id"] == "rare_alu_fault")
    assert rare["constructive_counterexample"]["reference_sum_hex"] != "0000000000000000"


@pytest.mark.skipif(
    any(shutil.which(tool) is None for tool in ("iverilog", "vvp", "yosys")),
    reason="Real local mutation experiment requires Icarus and Yosys",
)
def test_real_mutations_and_controls_account_for_missing_proofs(tmp_path):
    output = tmp_path / "verification"
    report = run_experiment(Path.cwd(), output, timeout=30)
    assert report["protocol_status"] == PROTOCOL_STATUS
    assert report["paper_protocol_location"] == str(PROTOCOL_PATH)
    assert report["protocol_sha256"] == hashlib.sha256(PROTOCOL_PATH.read_bytes()).hexdigest()
    assert (
        report["preregistration_sha256"]
        == hashlib.sha256((output / "plan.json").read_bytes()).hexdigest()
    )
    cases = {r["case_id"]: r for r in report["records"]}
    assert cases["syntax_truncation"]["checks"]["T2.C2"]["status"] == "FAIL"
    assert cases["wrong_modulus"]["checks"]["T3.C4"]["status"] == "FAIL"
    assert cases["wrong_reset"]["checks"]["T3.C4"]["status"] == "FAIL"
    assert cases["ignore_enable"]["checks"]["T3.C4"]["status"] == "FAIL"
    assert cases["wrong_hold"]["checks"]["T3.C4"]["status"] == "FAIL"
    assert cases["rare_alu_fault"]["weak_accepted"]
    for control in ("preserved_counter_control", "preserved_alu_control"):
        assert cases[control]["weak_accepted"]
    assert report["summary"]["weak_false_acceptances"] == 1
    assert report["summary"]["weak_detected_faults"] == 5
    # EQY may detect the sixth, simulation-escaping fault when real
    # SAT counterexample evidence is available.
    rare_formal = cases["rare_alu_fault"]["checks"]["T4.C6"]
    rare_detected = rare_formal["status"] == "FAIL"
    if rare_detected:
        assert rare_formal["counterexample_artifacts"]

    expected_detected = 5 + int(rare_detected)
    assert report["summary"]["observed_authoritative_check_detected_faults"] == expected_detected
    assert (
        report["summary"]["observed_authoritative_check_detection_rate_lower_bound"]
        == expected_detected / 6
    )
    assert report["summary"]["full_suite_detection_rate"] is None
    assert "full_detection_rate" not in report["summary"]
    assert report["summary"]["full_false_acceptance_rate"] is None
    for case in report["records"]:
        assert len(case["checks"]) == 14
        assert case["checks"]["T6.C10"]["status"] == "UNAVAILABLE"
        assert not case["full_accepted"]
        assert all(c["status"] in STATUS_VOCABULARY for c in case["checks"].values())
        assert case["checks"]["T3.C5"]["status"] == "UNAVAILABLE"
        assert case["checks"]["T8.C13"]["status"] == "PASS"
        if case["weak_accepted"]:
            assert case["checks"]["T1.C1"]["status"] == "PASS"
            assert case["checks"]["T2.C3"]["status"] == "PASS"
        for evidence in case["evidence"]:
            path = output / evidence["path"]
            assert hashlib.sha256(path.read_bytes()).hexdigest() == evidence["sha256"]
    assert json.loads((output / "verification.json").read_text()) == report
    with pytest.raises(FileExistsError):
        run_experiment(Path.cwd(), output)


def test_pareto_missing_or_cosmetic_evidence_cannot_pass():
    assert pareto_check(None)["status"] == "UNAVAILABLE"
    assert pareto_check(None, cosmetic_duplicate=True)["status"] == "FAIL"


@pytest.mark.parametrize(
    "selection,status",
    [
        ("IMPROVEMENT", "PASS"),
        ("TRADEOFF", "FAIL"),
        ("NO_GAIN", "FAIL"),
        ("INELIGIBLE", "NOT_RUN"),
        ("INCOMPLETE", "UNAVAILABLE"),
    ],
)
def test_pareto_check_reuses_independent_physical_selector(monkeypatch, selection, status):
    from types import SimpleNamespace

    from research import verification_experiment

    result = SimpleNamespace(status=selection, reason="Selector result", as_dict=lambda: {})
    monkeypatch.setattr(
        verification_experiment, "classify_physical_evaluation", lambda value: result
    )
    assert pareto_check(object())["status"] == status


def test_formal_not_proven_is_inconclusive_without_real_sat_witness(tmp_path):
    root = tmp_path / "proof"
    root.mkdir()
    report = {"status": "NOT_PROVEN", "eqy_output_directory": str(root)}
    unresolved = _formal_check(report)
    assert unresolved["status"] == "NOT_RUN"
    assert unresolved["tool_status"] == "NOT_PROVEN"
    assert unresolved["counterexample_artifacts"] == []

    run_dir = root / "strategies/example/induction"
    run_dir.mkdir(parents=True)
    (run_dir / "trace.vcd").write_text("$date\n$end\n")
    (run_dir / "run.log").write_text("No SAT evidence\n")
    assert _formal_check(report)["status"] == "NOT_RUN"
    (run_dir / "run.log").write_text("Dumping SAT model to VCD file trace.vcd\n")
    detected = _formal_check(report)
    assert detected["status"] == "FAIL"
    assert len(detected["counterexample_artifacts"]) == 1
    assert (
        detected["counterexample_artifacts"][0]["sha256"]
        == hashlib.sha256((run_dir / "trace.vcd").read_bytes()).hexdigest()
    )
