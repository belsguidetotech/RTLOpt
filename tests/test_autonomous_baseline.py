from pathlib import Path

import pytest

from agents.autonomous_baseline import prepare_reference


def fixture(tmp_path):
    calls = []
    state = {"manifest": "frozen", "toolchain": "pinned"}

    def identity():
        return dict(state)

    def measure(root):
        calls.append(root)
        (root / "compile.log").write_text("PASS")
        report = root / "baseline_report.json"
        report.write_text("verified baseline")
        return report

    def validate(report):
        assert report.read_text() == "verified baseline"

    kwargs = dict(identity=identity, measure=measure, validate=validate)
    return tmp_path / "campaign", calls, state, kwargs


def test_prepare_and_reuse(tmp_path):
    root, calls, _, kwargs = fixture(tmp_path)
    first = prepare_reference(root, **kwargs)
    assert prepare_reference(root, **kwargs) == first
    assert len(calls) == 1


def test_reject_changed_input(tmp_path):
    root, calls, state, kwargs = fixture(tmp_path)
    prepare_reference(root, **kwargs)
    state["toolchain"] = "different"
    with pytest.raises(ValueError, match="changed"):
        prepare_reference(root, **kwargs)
    assert len(calls) == 1


def test_reject_changed_raw_evidence(tmp_path):
    root, calls, _, kwargs = fixture(tmp_path)
    report = prepare_reference(root, **kwargs)
    (report.parent / "compile.log").write_text("tampered")
    with pytest.raises(ValueError, match="changed"):
        prepare_reference(root, **kwargs)
    assert len(calls) == 1


def test_incomplete_reference_never_overwritten(tmp_path):
    root, _, _, kwargs = fixture(tmp_path)
    (root / "reference").mkdir(parents=True)
    (root / "reference" / "partial.log").write_text("interrupted")
    with pytest.raises(ValueError):
        prepare_reference(root, **kwargs)
    assert (root / "reference" / "partial.log").read_text() == "interrupted"


def test_reject_unrelated_existing_campaign(tmp_path):
    root, calls, _, kwargs = fixture(tmp_path)
    root.mkdir()
    (root / "historical.jsonl").write_text("old")
    with pytest.raises(ValueError, match="new output"):
        prepare_reference(root, **kwargs)
    assert not calls


def test_failed_validation_does_not_create_receipt(tmp_path):
    root, calls, _, kwargs = fixture(tmp_path)

    def reject(_report: Path):
        raise ValueError("failed oracle")

    kwargs["validate"] = reject
    with pytest.raises(ValueError, match="failed oracle"):
        prepare_reference(root, **kwargs)
    assert not (root / "reference" / "reference_receipt.json").exists()
    assert len(calls) == 1
