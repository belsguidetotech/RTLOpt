"""Experiment A baseline import is hash-bound and never implies physical PPA."""

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from research import experiment_a_preflight as preflight

REPO = Path(__file__).resolve().parents[1]
REPORT = REPO / preflight.REFERENCE / "baseline_report.json"


def test_imported_baseline_inputs_and_generic_only_provenance():
    inputs = preflight.validate_baseline_inputs(REPO, preflight.MANIFEST, REPORT)
    assert len(inputs) == 4
    assert hashlib.sha256(REPORT.read_bytes()).hexdigest() == preflight.REPORT_SHA
    provenance = json.loads((REPORT.parent / "import_provenance.json").read_text())
    assert provenance["validated_input_hashes"] == inputs
    assert provenance["archive_digest_verified"]
    assert provenance["physical_ppa_status"] == "NOT_MEASURED"
    assert provenance["source_artifact_id"] == 14357450044


@pytest.mark.parametrize("field", ["manifest", "specification", "rtl_files", "testbenches"])
def test_baseline_rejects_stale_input_hash(tmp_path, field):
    report = json.loads(REPORT.read_text())
    entry = report["design"][field]
    if isinstance(entry, list):
        entry = entry[0]
    entry["sha256"] = "0" * 64
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="input hash mismatch"):
        preflight.validate_baseline_inputs(REPO, preflight.MANIFEST, baseline)


def _fake_github(monkeypatch):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("reference/counter_12/baseline_report.json", REPORT.read_bytes())
        archive.writestr("reference/rtlopt_mac/baseline_report.json", "never import other designs")
        archive.writestr("reference/counter_12/functional_sim.vvp", "binary omitted")
    blob = stream.getvalue()
    digest = hashlib.sha256(blob).hexdigest()
    monkeypatch.setattr(preflight, "ARCHIVE_SHA", digest)
    metadata = {
        "id": preflight.ARTIFACT_ID,
        "digest": f"sha256:{digest}",
        "expired": False,
        "workflow_run": {"id": preflight.RUN_ID, "head_sha": preflight.SOURCE_SHA},
    }

    def github(path):
        return blob if path.endswith("/zip") else json.dumps(metadata).encode()

    return github, metadata


def test_import_filters_other_designs_and_is_idempotent(tmp_path, monkeypatch):
    github, _ = _fake_github(monkeypatch)
    output = tmp_path / "reference"
    first = preflight.import_baseline(REPO, output, github=github)
    second = preflight.import_baseline(REPO, output, github=github)
    assert first == second
    assert {p.name for p in output.iterdir()} == {"baseline_report.json", "import_provenance.json"}
    (output / "baseline_report.json").write_text("tampered")
    with pytest.raises(ValueError, match="Existing baseline evidence differs"):
        preflight.import_baseline(REPO, output, github=github)


def test_import_rejects_wrong_source_run_before_writing(tmp_path, monkeypatch):
    github, metadata = _fake_github(monkeypatch)
    metadata["workflow_run"]["id"] = 1
    with pytest.raises(ValueError, match="provenance mismatch"):
        preflight.import_baseline(REPO, tmp_path / "reference", github=github)
    assert not (tmp_path / "reference").exists()


def test_import_rejects_archive_digest_before_writing(tmp_path, monkeypatch):
    github, _ = _fake_github(monkeypatch)

    def corrupted(path):
        return b"corrupted" if path.endswith("/zip") else github(path)

    with pytest.raises(ValueError, match="archive digest mismatch"):
        preflight.import_baseline(REPO, tmp_path / "reference", github=corrupted)
    assert not (tmp_path / "reference").exists()


def test_manual_preflight_cannot_execute_paid_step_and_outputs_inside_checkout():
    workflow = (REPO / ".github/workflows/dac-sonnet-glm-live.yml").read_text()
    assert "workflow_dispatch:" in workflow
    assert "LIVE_RESULTS=$GITHUB_WORKSPACE/experiments/" in workflow
    assert '"$RUNNER_TEMP/dac-sonnet-glm-live/results"' not in workflow
    execute_step = workflow.split("- name: Execute preregistered live trial")[1].split("- name:")[0]
    assert "!" in execute_step.split("run:")[0]
    assert "inputs.preflight_only" in execute_step.split("run:")[0]
    assert "inputs.confirm_paid_and_remote_execution" in execute_step.split("run:")[0]
