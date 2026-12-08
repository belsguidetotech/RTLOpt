"""Offline qualification of retry policy and deterministic report helpers."""

import json

import pytest

from agents.full_reflection import AuditedChat, FullReflectionConfig, reconstruct_feedback
from agents.full_report import checked, digest, metric_rows
from agents.inference.client import InferenceError

VALID = json.dumps(
    {
        "diagnosis": "Evidence grounded diagnosis",
        "lesson": "A testable reusable lesson",
        "next_transformation": "Try a distinct arithmetic architecture",
        "risk": "Prove all outputs remain equivalent",
    }
)


class FakeChat:
    def __init__(self, results):
        self.results = iter(results)
        self.budgets = []

    def generate(self, **kwargs):
        self.budgets.append(kwargs["max_tokens"])
        value = next(self.results)
        if isinstance(value, Exception):
            raise value
        return value


def test_retry_length_and_termination(tmp_path):
    chat = FakeChat(
        [
            InferenceError("empty", code="EMPTY_TEXT", event={"finish_reason": "length"}),
            InferenceError(
                "terminated", code="UNEXPECTED_TERMINATION", event={"finish_reason": "error"}
            ),
            (VALID, "stop", {"outcome": "OK"}),
        ]
    )
    adapter = AuditedChat(
        FullReflectionConfig(), tmp_path / "journal", chat=chat, sleep=lambda _: None
    )
    response, _, _ = adapter.generate(
        system_prompt="system", user_prompt="evidence", max_tokens=16384
    )
    assert response == VALID
    assert chat.budgets == [16384, 32768, 32768]
    assert len(list((tmp_path / "journal").glob("*.result.json"))) == 3
    with pytest.raises(InferenceError, match="reconciliation"):
        adapter.generate(system_prompt="system", user_prompt="evidence", max_tokens=16384)


def test_exhaustion_is_not_fallback(tmp_path):
    chat = FakeChat(
        [InferenceError("empty", code="EMPTY_TEXT", event={"finish_reason": "length"})] * 3
    )
    adapter = AuditedChat(
        FullReflectionConfig(), tmp_path / "journal", chat=chat, sleep=lambda _: None
    )
    with pytest.raises(InferenceError):
        adapter.generate(system_prompt="system", user_prompt="evidence", max_tokens=16384)
    assert len(chat.budgets) == 3


def test_reconstruction_is_bounded():
    feedback = reconstruct_feedback(json.loads(VALID), "x" * 3000)
    assert len(feedback) == 2048
    assert "UNVERIFIED_REFLECTIVE_STRATEGY" in feedback
    assert "Try a distinct arithmetic architecture" in feedback


def test_evidence_hash_and_path(tmp_path):
    f = tmp_path / "evaluation.json"
    f.write_text("{}")
    ref = {"path": str(f), "sha256": digest(f)}
    assert checked(ref, tmp_path) == f
    f.write_text('{"changed":true}')
    with pytest.raises(ValueError):
        checked(ref, tmp_path)


def test_metric_export_keeps_native_units():
    m = {
        "status": "COMPARABLE",
        "baseline": {"value": 10},
        "candidate": {"value": 8, "endpoint": "post_route", "unit": "um2", "settings_sha256": "s"},
        "absolute_change": -2,
        "relative_change_pct": -20,
    }
    rows = metric_rows({"ppa_comparison": {"metrics": {"final_stdcell_area_um2": m}}}, "a", 1)
    assert rows[0]["baseline"] == 10 and rows[0]["candidate"] == 8
    assert rows[0]["relative_change_pct"] == -20


def test_ambiguous_transport_stops(tmp_path):
    chat = FakeChat([InferenceError("timeout", code="TIMEOUT", event={"outcome": "TIMEOUT"})])
    adapter = AuditedChat(
        FullReflectionConfig(), tmp_path / "journal", chat=chat, sleep=lambda _: None
    )
    with pytest.raises(InferenceError):
        adapter.generate(system_prompt="system", user_prompt="evidence", max_tokens=16384)
    assert chat.budgets == [16384]


def test_launcher_preserves_fresh_baseline_output(tmp_path, monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace

    from agents import full_workflow as workflow
    from agents.autonomous_baseline import prepare_reference

    monkeypatch.setattr(workflow, "REPO", tmp_path)
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "test-only")
    monkeypatch.setenv("RTLOPT_LEARNER_API_KEY", "test-only")

    manifest = tmp_path / "design.toml"
    pins = tmp_path / "pins.toml"
    toolchain = tmp_path / "toolchain.toml"

    for file in (manifest, pins, toolchain):
        file.write_text("")

    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps(
            {
                "designs": [
                    {
                        "id": "alu64",
                        "manifest": "design.toml",
                        "physical_pins": "pins.toml",
                        "testbench_top": "tb",
                        "success_marker": "PASS",
                    }
                ]
            }
        )
    )

    monkeypatch.setattr(workflow.shutil, "which", lambda _: "/fake/gh")
    monkeypatch.setattr(
        workflow.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=0),
    )
    monkeypatch.setattr(
        workflow.subprocess,
        "check_output",
        lambda cmd, **k: "" if "status" in cmd else "test-revision",
    )

    def measure(root):
        report = root / "baseline_report.json"
        report.write_text("{}")
        return report

    class FakeProcess:
        stdout = ["Baseline initialized"]

        def __init__(self, cmd, **kwargs):
            output = Path(cmd[cmd.index("--output-dir") + 1])

            # Exercise the real fail-closed baseline initializer.
            prepare_reference(
                output,
                identity=lambda: {"test": True},
                measure=measure,
                validate=lambda _: None,
            )

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def wait(self):
            return 0

    monkeypatch.setattr(workflow.subprocess, "Popen", FakeProcess)

    monkeypatch.setattr(
        workflow,
        "build_report",
        lambda *a, **k: {"status": "COMPLETE"},
    )

    assert (
        workflow.main(
            [
                "--catalog",
                str(catalog),
                "--toolchain",
                str(toolchain),
                "--design",
                "alu64",
                "--run-id",
                "test-baseline",
                "--attempts",
                "2",
                "--execute",
            ]
        )
        == 0
    )

    root = tmp_path / "experiments/academy-full/test-baseline"

    assert (root / "alu64.console.log").is_file()
    assert (root / "alu64/reference/reference_receipt.json").is_file()
