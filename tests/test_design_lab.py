"""No-spend contract checks for the generic RTLRecipe design experiment."""

import csv
import json
import shutil
from pathlib import Path

import pytest

from research import design_lab


def test_existing_mac_manifest_has_real_testbench_and_physical_pins():
    config = design_lab._config(design_lab.REPO / "benchmarks/open_source/rtlopt/mac/design.toml")
    assert config["design_id"] == "rtlopt_mac"
    assert config["testbench_top"] == "rtlopt_mac_tb"
    assert config["success_marker"] == "RTLRECIPE_MAC_PASS"
    assert config["physical_pins"].endswith("rtlopt_mac_orfs.toml")
    assert config["files"][config["manifest"]]


def test_manifest_must_be_inside_benchmark_or_submission_area(tmp_path: Path):
    candidate = tmp_path / "design.toml"
    candidate.write_text("[design]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="benchmarks/ or submissions/"):
        design_lab._allowed(candidate)


def test_no_candidate_has_no_passes():
    assert design_lab._checks(None, has_constraints=False) == {}


def test_missing_formal_never_promotes_and_missing_drc_energy_are_not_pass():
    candidate = {
        "stages": {
            "input_validation": {"status": "PASS"},
            "compilation": {"status": "PASS"},
            "functional_simulation": {"status": "PASS"},
            "generic_synthesis": {"status": "PASS"},
            "physical_ppa": {"status": "NOT_RUN"},
        },
        "formal_equivalence": {"status": "NOT_RUN"},
    }
    matrix = design_lab._checks(candidate, has_constraints=True)
    assert matrix["T1.C1"][0] == "PASS"
    assert matrix["T2.C2"][0] == "PASS"
    assert matrix["T3.C4"][0] == "PASS"
    assert matrix["T4.C6"][0] == "NOT_RUN"
    assert matrix["T5.C7"][0] == "PASS"
    for check in ("T2.C3", "T3.C5", "T6.C10", "T7.C12", "T8.C13"):
        assert matrix[check][0] == "UNAVAILABLE"
    assert matrix["T8.C14"][0] == "NOT_RUN"


def test_formal_mismatch_is_a_failure_not_inconclusive():
    record = {
        "stages": {"formal_equivalence": {"status": "FAIL"}},
        "formal_equivalence": {"status": "FAIL"},
    }
    assert design_lab._checks(record, has_constraints=False)["T4.C6"][0] == "FAIL"


def test_exact_protocol_has_fourteen_unique_checks():
    import yaml

    protocol = yaml.safe_load(design_lab.PROTOCOL.read_text(encoding="utf-8"))
    checks = [c["id"] for f in protocol["families"] for c in f["checks"]]
    assert len(protocol["families"]) == 8
    assert len(checks) == len(set(checks)) == 14


@pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("iverilog", "vvp", "yosys")),
    reason="Real local Icarus/Yosys tools are required",
)
def test_no_spend_golden_baseline_produces_honest_report(tmp_path: Path):
    root = tmp_path / "design-lab-run"
    manifest = design_lab.REPO / "benchmarks/open_source/rtllm/counter_12/design.toml"
    design_lab.prepare(manifest, root)
    design_lab.export_report(root)
    with (root / "exports/checks.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 14
    assert all(row["candidate_id"] == "NO_CANDIDATE" for row in rows)
    assert all(row["status"] == "NOT_RUN" for row in rows)
    assert (root / "exports/report.md").is_file()
    assert (root / "exports/trajectory.mmd").is_file()


@pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("iverilog", "vvp", "yosys")),
    reason="Real Icarus/Yosys are required for the MAC golden smoke test",
)
def test_mac_real_golden_baseline_and_no_spend_report(tmp_path: Path):
    """Run the actual MAC TB and Yosys; a golden baseline is not a PPA result."""
    run_dir = tmp_path / "mac-golden-smoke"
    manifest = design_lab.REPO / "benchmarks/open_source/rtlopt/mac/design.toml"
    design_lab.prepare(manifest, run_dir)
    admission = json.loads((run_dir / "baseline_admission.json").read_text())
    report = json.loads((run_dir / "baseline/baseline_report.json").read_text())
    assert admission["status"] == "PASS"
    assert all(
        report[name]["status"] == "PASS"
        for name in ("compilation", "functional_validation", "generic_synthesis")
    )
    assert report["physical_ppa"]["status"] == "NOT_MEASURED"
    design_lab.export_report(run_dir)
    with (run_dir / "exports/checks.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 14
    assert all(row["candidate_id"] == "NO_CANDIDATE" for row in rows)
    assert all(row["status"] == "NOT_RUN" for row in rows)
    exported = json.loads((run_dir / "exports/report.json").read_text())
    assert exported["design"]["design_id"] == "rtlopt_mac"
    assert exported["candidates"] == []


@pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("iverilog", "vvp", "yosys")),
    reason="Real Icarus/Yosys are required for the MAC tamper regression",
)
def test_mac_tampered_baseline_blocks_agents_and_report(tmp_path: Path):
    """Changing only baseline_report.json must block inference and reporting."""
    run_dir = tmp_path / "mac-baseline-tamper"
    manifest = design_lab.REPO / "benchmarks/open_source/rtlopt/mac/design.toml"
    design_lab.prepare(manifest, run_dir)
    baseline = run_dir / "baseline/baseline_report.json"
    baseline.write_text(baseline.read_text(encoding="utf-8") + "X", encoding="utf-8")
    with pytest.raises(ValueError, match="baseline report hash/path mismatch"):
        design_lab.execute(run_dir, 1, "local", "deterministic", None, False)
    with pytest.raises(ValueError, match="baseline report hash/path mismatch"):
        design_lab.export_report(run_dir)


@pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("iverilog", "vvp", "yosys")),
    reason="Real Icarus/Yosys required for source-bound candidate export regression",
)
def test_mac_tampered_candidate_cannot_appear_in_report(tmp_path: Path):
    run_dir = tmp_path / "mac-candidate-tamper"
    manifest = design_lab.REPO / "benchmarks/open_source/rtlopt/mac/design.toml"
    design_lab.prepare(manifest, run_dir)
    candidate_root = run_dir / "campaign" / "0123456789ab"
    candidate_root.mkdir(parents=True)
    rtl_file = candidate_root / "candidate.v"
    rtl_file.write_text("module mac; endmodule", encoding="utf-8")
    proposal = {
        "candidate_id": candidate_root.name,
        "model": "test-only",
        "reference_module": "mac",
        "reference_rtl": str(manifest.parent / "mac.v"),
        "spec_path": str(manifest.parent / "spec.md"),
        "baseline_report": str(run_dir / "baseline/baseline_report.json"),
        "rtl_path": str(rtl_file),
        "hypothesis": "Synthetic tampered artifact for integrity test",
        "parent_sha256": "0" * 64,
        "spec_sha256": "0" * 64,
        "baseline_report_sha256": design_lab.sha256_file(run_dir / "baseline/baseline_report.json"),
        "candidate_sha256": "0" * 64,
        "finish_reason": None,
        "repair_count": 0,
        "preflight_status": "PASS",
        "preflight_error": None,
        "validation_errors": [],
        "status": "GENERATED_PREFLIGHT_PASSED",
    }
    (candidate_root / "proposal.json").write_text(json.dumps(proposal), encoding="utf-8")
    with pytest.raises(
        ValueError, match="Candidate RTL missing, outside attempt, or hash mismatch"
    ):
        design_lab.export_report(run_dir)


def test_physical_summary_never_claims_unmeasured_gain():
    assert design_lab._physical_summary(None) == {
        "status": "NOT_RUN",
        "classification": "NOT_RUN",
        "metrics": {},
    }
    assert design_lab._physical_summary({"stages": {"physical_ppa": {"status": "FAIL"}}}) == {
        "status": "FAIL",
        "classification": "NOT_RUN",
        "metrics": {},
    }


def test_physical_summary_uses_authoritative_classifier(monkeypatch):
    from types import SimpleNamespace

    validated = []

    def validate(payload):
        validated.append(payload)
        return payload

    monkeypatch.setattr(design_lab.EvaluationResult, "model_validate", validate)
    monkeypatch.setattr(
        design_lab,
        "classify_physical_evaluation",
        lambda _record: SimpleNamespace(status="IMPROVEMENT", reason="No regressions"),
    )
    payload = {
        "evaluation_id": "ppa-44233822594-15c889c78afd-auto-01",
        "stages": {"physical_ppa": {"status": "PASS"}},
        "ppa_comparison": {
            "metrics": {
                "routed_cell_area_um2": {
                    "status": "COMPARABLE",
                    "baseline": {"value": 5619.14},
                    "candidate": {"value": 5490.27, "unit": "um2"},
                    "relative_change_pct": -2.29,
                }
            }
        },
    }
    summary = design_lab._physical_summary(payload)
    assert validated == [payload]
    assert summary["status"] == "PASS"
    assert summary["classification"] == "IMPROVEMENT"
    assert summary["run_id"] == 44233822594
    assert summary["metrics"]["routed_cell_area_um2"]["delta_pct"] == -2.29


def test_inference_failure_report_preserves_timeout_and_sha(tmp_path: Path):
    campaign = tmp_path / "campaign"
    attempt = campaign / "eb0725d80edc"
    attempt.mkdir(parents=True)
    record = {
        "status": "INFERENCE_FAILED",
        "candidate_id": attempt.name,
        "stage": "hypothesis",
        "error_code": "INFERENCE_ERROR",
    }
    receipt = attempt / "inference_failure.json"
    receipt.write_text(json.dumps(record), encoding="utf-8")
    ledger = campaign / "design-lab.jsonl"
    ledger.write_text(
        json.dumps(
            {
                "event": "INFERENCE_FAILED",
                "attempt_id": attempt.name,
                "stage": "hypothesis",
                "error_code": "INFERENCE_ERROR",
                "evidence_sha256": design_lab.sha256_file(receipt),
            }
        )
        + "\n",
        encoding="utf-8",
    )
    failure = design_lab._inference_failures(tmp_path)
    assert len(failure) == 1
    assert failure[0]["status"] == "RECORDED"
    assert failure[0]["stage"] == "hypothesis"
    assert failure[0]["error_code"] == "INFERENCE_ERROR"
    receipt.write_text(receipt.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="ledger/evidence mismatch"):
        design_lab._inference_failures(tmp_path)


def test_orphaned_inference_failure_is_explicitly_unrecorded(tmp_path: Path):
    attempt = tmp_path / "campaign" / "eb0725d80edc"
    attempt.mkdir(parents=True)
    (attempt / "inference_failure.json").write_text(
        json.dumps(
            {
                "status": "INFERENCE_FAILED",
                "candidate_id": attempt.name,
                "stage": "hypothesis",
                "error_code": "INFERENCE_ERROR",
            }
        ),
        encoding="utf-8",
    )
    assert design_lab._inference_failures(tmp_path)[0]["status"] == "UNRECORDED"


def test_inference_failure_ledger_without_receipt_is_rejected(tmp_path: Path):
    root = tmp_path / "campaign"
    root.mkdir()
    (root / "design-lab.jsonl").write_text(
        json.dumps(
            {
                "event": "INFERENCE_FAILED",
                "attempt_id": "eb0725d80edc",
                "stage": "hypothesis",
                "error_code": "INFERENCE_ERROR",
                "evidence_sha256": "0" * 64,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Missing Designer inference failure evidence"):
        design_lab._inference_failures(tmp_path)
