import json

import pytest

from scripts.physical import ppa_report as report


def sample():
    return {
        "schema_version": "rtlrecipe.ppa_result.v1",
        "status": "PASS",
        "verification_status": "PASS",
        "gates": dict.fromkeys(report.GATES, "PASS"),
        "evidence_level": "worker_validated_results_only",
        "energy": {"status": "NOT_MEASURED"},
        "physical_profile": "combinational_io",
        "settings_sha256": "a" * 64,
        "verification_sha256": "b" * 64,
        "manifest_sha256": "c" * 64,
        "run_id": "123",
        "run_attempt": 1,
        "metrics": {
            key: {
                "status": "COMPARABLE",
                "endpoint": "post_route",
                "unit": "test",
                "settings_sha256": "a" * 64,
                "baseline": 100,
                "candidate": 80,
                "absolute_change": -20,
                "relative_change_pct": -20,
            }
            for key in report.COMMON
        },
    }


def test_log_and_reports(tmp_path):
    result = sample()
    line = "job\tPublish PPA results without artifacts\t2026-12-16T00:00:00Z "
    log = line + report.MARKER + json.dumps(result)
    parsed = report.validate(report.parse_log(log), {"run_id": "123"})
    target = tmp_path / "reports"
    report.write_reports(target, parsed)
    assert json.loads((target / "ppa_results.json").read_text()) == result
    assert "-20" in (target / "ppa_summary.csv").read_text()
    assert "no independent raw-evidence replay" in (target / "ppa_report.md").read_text()
    with pytest.raises(FileExistsError):
        report.write_reports(target, parsed)
    with pytest.raises(ValueError):
        report.parse_log(log + "\n" + log)


@pytest.mark.parametrize("field,value", [("run_id", "456"), ("status", "FAIL"), ("gates", {})])
def test_wrong_identity_or_failed_gates(field, value):
    result = sample()
    result[field] = value
    with pytest.raises(ValueError):
        report.validate(result, {"run_id": "123"})


def test_bad_metric():
    result = sample()
    result["metrics"]["setup_wns_ns"]["absolute_change"] = 50
    with pytest.raises(ValueError):
        report.validate(result, {})


def test_emit(tmp_path, monkeypatch, capsys):
    result = sample()
    comparison = tmp_path / "comparison.json"
    verification = tmp_path / "verification.json"
    proof = {
        "status": "PASS",
        "stages": {gate: {"status": "PASS"} for gate in report.GATES},
        "manifest_sha256": "d" * 64,
        "pins_sha256": "e" * 64,
        "testbench_top": "tb",
        "success_marker": "PASS",
    }
    verification.write_text(json.dumps(proof))
    result.update(verification_sha256=report.sha(verification.read_bytes()), repo_commit="f" * 40)
    comparison.write_text(json.dumps(result))
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    monkeypatch.setenv("GITHUB_SHA", "f" * 40)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    report.emit(comparison, verification)
    emitted = report.parse_log(capsys.readouterr().out)
    assert emitted["status"] == "PASS"
    assert emitted["pins_sha256"] == "e" * 64
    assert not (tmp_path / "summary.md").exists()


def test_missing_comparison(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    report.emit(tmp_path / "missing.json", tmp_path / "missing-verification.json")
    assert report.parse_log(capsys.readouterr().out)["status"] == "UNAVAILABLE"
    assert not (tmp_path / "summary.md").exists()
