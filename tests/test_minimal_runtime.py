"""Exercise the supported CLI through Academy with only the model stubbed."""

import asyncio
import importlib
import json
import shutil
import sys
from pathlib import Path

import pytest
import requests

from agents import run_campaign
from agents.designer import sha256_text
from agents.evaluation_tools import CandidateToolAdapter
from agents.inference.client import OpenAICompatibleChat
from agents.schemas import (
    CampaignEvent,
    CandidateProposal,
    DesignerRunMetadata,
    EvaluationResult,
    ExperimentResult,
    ExperimentSettings,
    LearningRecord,
)
from rtlbaseline.config import load_design
from rtlbaseline.stages import equivalence

ROOT = Path(__file__).resolve().parents[1]
PORTS = "module muxless(input [7:0] a, b, output [7:0] y);"
BASE = f"{PORTS} (* keep *) wire [7:0] partial = a + b; assign y = partial - b; endmodule"
SMALL = f"{PORTS} assign y = a; endmodule"
SAME_COST = f"{PORTS} assign y = ~(~a); endmodule"


def test_import_every_retained_runtime_module():
    for folder in ("agents", "rtlbaseline", "scripts"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            parts = path.relative_to(ROOT).with_suffix("").parts
            importlib.import_module(".".join(parts[:-1] if parts[-1] == "__init__" else parts))


@pytest.fixture
def design(tmp_path, monkeypatch):
    absent = [tool for tool in ("iverilog", "vvp", "yosys") if shutil.which(tool) is None]
    if absent:
        pytest.skip("Missing local EDA: " + ", ".join(absent))
    inputs = tmp_path / "third_party_design"
    inputs.mkdir()
    (inputs / "gold.sv").write_bytes((BASE + "\r\n").encode())
    (inputs / "spec.txt").write_text("The output must equal input a for every a and b.")
    (inputs / "constraint.sdc").write_text("# No timing target for this generic synthesis test\n")
    (inputs / "oracle.v").write_text(
        "module judge; reg [7:0] a,b; wire [7:0] y; integer i,j;"
        "muxless dut(a,b,y); initial begin "
        "for(i=0;i<256;i=i+1) for(j=0;j<256;j=j+1) begin "
        'a=i; b=j; #1; if(y!==i[7:0]) $fatal(1,"mismatch"); end '
        '$display("ORACLE_ACCEPT"); $finish; end endmodule\n'
    )
    manifest = inputs / "design.toml"
    manifest.write_text(
        '[design]\nid="unseen-muxless"\nsource="unit-fixture"\n'
        'source_kind="open_source"\ntop_module="muxless"\n'
        '[files]\nrtl=["gold.sv"]\ntestbenches=["oracle.v"]\n'
        'specification="spec.txt"\nconstraints="constraint.sdc"\n'
    )
    for env in ("RTLOPT_INFERENCE_POLICY", "RTLOPT_OPENROUTER_PROVIDER", "RTLOPT_LLM_SEND_SEED"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("RTLOPT_DESIGNER_PROVIDER", "openai_compatible")
    monkeypatch.setenv("RTLOPT_LLM_MODEL", "mock/rtl")
    monkeypatch.setenv("RTLOPT_LLM_BASE_URL", "http://localhost:43210/v1")
    monkeypatch.setenv("RTLOPT_LLM_SEED", "0")
    common = [
        "--manifest",
        str(manifest),
        "--testbench-top",
        "judge",
        "--success-marker",
        "ORACLE_ACCEPT",
    ]
    baseline = tmp_path / "reference"
    output = tmp_path / "trials"

    def cli(command, *args):
        monkeypatch.setattr(sys, "argv", ["agents.run_campaign", command, *common, *args])
        return asyncio.run(run_campaign.main())

    assert cli("prepare", "--output-dir", str(baseline)) == 0

    def run(*args):
        return cli(
            "run",
            "--output-dir",
            str(output),
            "--baseline-report",
            str(baseline / "baseline_report.json"),
            "--execute",
            *args,
        )

    return run, output, manifest


def model_outputs(monkeypatch, *sources):
    stream = iter(sources)
    calls = []

    def generate(self, *, system_prompt, user_prompt, max_tokens):
        calls.append((self.settings.seed, user_prompt))
        if "Propose ONE concrete" in user_prompt:
            text = "Remove carry logic while preserving output for all a and b."
        else:
            text = next(stream)
        return (
            text,
            "stop",
            {
                "model_requested": self.settings.model,
                "response_sha256": sha256_text(text),
                "max_tokens_requested": max_tokens,
                "user_prompt_sha256": sha256_text(user_prompt),
            },
        )

    monkeypatch.setattr(OpenAICompatibleChat, "generate", generate)
    return calls


def one_result(root):
    result = ExperimentResult.model_validate_json((root / "result.json").read_text())
    ExperimentSettings.model_validate_json((root / "experiment.json").read_text())
    proofs = []
    for file, schema in (
        ("proposal.json", CandidateProposal),
        ("run_metadata.json", DesignerRunMetadata),
        ("evaluation.json", EvaluationResult),
        ("learning.json", LearningRecord),
    ):
        for path in root.rglob(file):
            parsed = schema.model_validate_json(path.read_text())
            if schema is EvaluationResult:
                proofs.append(parsed)
    for line in Path(result.ledger.path).read_text().splitlines():
        CampaignEvent.model_validate_json(line)
    assert all(Path(ref.path).exists() for ref in result.evidence)
    return result, proofs


def mock_formal(monkeypatch, status):
    monkeypatch.setattr(
        CandidateToolAdapter,
        "run_formal",
        lambda self, **kwargs: {"status": status, "tool": "mock-eqy", "reason": status},
    )


@pytest.mark.parametrize(
    ("raw", "formal"), [("UNAVAILABLE", "UNAVAILABLE"), ("FAIL", "FAIL"), ("TIMEOUT", "TIMEOUT")]
)
def test_profitable_unproved_candidates_cannot_win(design, monkeypatch, raw, formal):
    run, output, _ = design
    calls = model_outputs(monkeypatch, SMALL, SAME_COST)
    mock_formal(monkeypatch, raw)
    assert run("--max-iterations", "2") == 0
    result, evaluations = one_result(output / "trial-0")
    assert result.status == "NO_ELIGIBLE_IMPROVEMENT"
    assert result.attempts_started == 2
    assert len(evaluations) == 2
    for host in evaluations:
        assert host.formal_equivalence.status == formal
        assert all(host.stages[stage].status == "PASS" for stage in run_campaign.GATES)
    evaluations.sort(key=lambda item: item.created_at_utc)
    first = evaluations[0]
    lesson = LearningRecord.model_validate_json(
        (
            output
            / "trial-0"
            / first.candidate_id
            / "learning"
            / first.evaluation_id
            / "learning.json"
        ).read_bytes()
    )
    assert lesson.feedback_for_designer in calls[-1][1]


def test_mocked_model_improvement_repeat_and_isolated_trials(design, monkeypatch):
    run, output, _ = design
    calls = model_outputs(monkeypatch, SMALL, SMALL, SMALL, SMALL)
    mock_formal(monkeypatch, "PASS")
    assert (
        run("--max-iterations", "3", "--seeds", "11", "29", "--stop-policy", "adaptive_budget") == 0
    )
    selected = set()
    for seed in (11, 29):
        result, evaluations = one_result(output / f"trial-{seed}")
        assert result.status == "IMPROVEMENT"
        assert result.attempts_started == 2
        assert result.stop_reason == "REPEATED"
        assert len(evaluations) == 1
        assert result.selected_candidate_ids == (evaluations[0].candidate_id,)
        selected.update(result.selected_candidate_ids)
    assert len(selected) == 2
    assert [seed for seed, _ in calls] == [11] * 4 + [29] * 4
    assert (
        run("--max-iterations", "3", "--seeds", "11", "29", "--stop-policy", "adaptive_budget") == 0
    )
    assert len(calls) == 8


def test_verified_no_improvement_stops_early(design, monkeypatch):
    run, output, _ = design
    # The extra destination wire changes RTL syntax without changing the synthesized cell count.
    model_outputs(monkeypatch, BASE.replace("assign y", "wire [7:0] t; assign y = t; assign t"))
    mock_formal(monkeypatch, "PASS")
    assert (
        run("--max-iterations", "3", "--no-gain-patience", "1", "--stop-policy", "adaptive_budget")
        == 0
    )
    result, evaluations = one_result(output / "trial-0")
    assert result.status == "NO_ELIGIBLE_IMPROVEMENT"
    assert result.stop_reason == "NO_IMPROVEMENT"
    assert result.attempts_started == len(evaluations) == 1


def test_completed_attempt_recovery_reuses_evidence_and_rejects_source_change(design, monkeypatch):
    run, output, _ = design
    calls = model_outputs(monkeypatch, SMALL)
    mock_formal(monkeypatch, "PASS")
    write = run_campaign._write_json

    def interrupt(path, value):
        if path.name == "result.json":
            raise RuntimeError("interrupted before final receipt")
        return write(path, value)

    monkeypatch.setattr(run_campaign, "_write_json", interrupt)
    with pytest.raises(RuntimeError, match="interrupted"):
        run("--max-iterations", "1")
    monkeypatch.setattr(run_campaign, "_write_json", write)
    assert run("--max-iterations", "1") == 0
    result, _ = one_result(output / "trial-0")
    assert result.status == "IMPROVEMENT"
    assert len(calls) == 2
    monkeypatch.setattr(run_campaign, "_source_identity", lambda: {"changed.py": "0" * 64})
    with pytest.raises(ValueError, match="source, inputs or settings changed"):
        run("--max-iterations", "1")


def test_inference_timeout_records_no_candidate(design, monkeypatch):
    run, output, _ = design

    def timeout(*args, **kwargs):
        raise requests.Timeout("timeout")

    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "offline-test-token")
    monkeypatch.setattr(requests.Session, "post", timeout)
    assert run("--max-iterations", "3") == 1
    root = output / "trial-0"
    result, evaluations = one_result(root)
    assert result.stop_reason == "INFERENCE_FAILED"
    assert result.attempts_started == 1
    assert result.selected_candidate_ids == ()
    assert evaluations == []
    (failure,) = root.rglob("inference_failure.json")
    receipt = json.loads(failure.read_text())
    assert receipt["error_code"] == receipt["events"][0]["outcome"] == "TIMEOUT"
    assert len(receipt["events"][0]["request_sha256"]) == 64


def test_real_formal_or_explicit_unavailable(design, monkeypatch):
    run, output, _ = design
    model_outputs(monkeypatch, SMALL)
    assert run("--max-iterations", "1") == 0
    result, evaluations = one_result(output / "trial-0")
    (evaluation,) = evaluations
    if shutil.which("eqy") is None:
        assert evaluation.formal_equivalence.status == "UNAVAILABLE"
        assert result.status == "NO_ELIGIBLE_IMPROVEMENT"
        pytest.skip("EQY unavailable. Real compile, simulation and synthesis completed.")
    assert evaluation.formal_equivalence.status == "PROVED"
    assert result.status == "IMPROVEMENT"


def test_yosys_interface_gate_rejects_unconnected_port(design, tmp_path, monkeypatch):
    _, _, manifest = design
    candidate = tmp_path / "missing_input.v"
    candidate.write_text("module muxless(input [7:0] a, output [7:0] y); assign y=a; endmodule")
    monkeypatch.setattr(equivalence.shutil, "which", lambda executable: executable)
    outcome = equivalence.check_equivalence(
        load_design(manifest), candidate_files=[candidate], log_dir=tmp_path / "formal"
    )
    assert outcome["status"] == "FAIL"
    assert "interface" in outcome["reason"]


def test_interrupted_attempt_is_charged_and_next_attempt_is_isolated(design, monkeypatch):
    run, output, _ = design

    def crash(*args, **kwargs):
        raise RuntimeError("interrupted inference worker")

    monkeypatch.setattr(OpenAICompatibleChat, "generate", crash)
    with pytest.raises(RuntimeError, match="interrupted inference worker"):
        run("--max-iterations", "2")
    root = output / "trial-0"
    ledger = root / "trial-0.jsonl"
    start = CampaignEvent.model_validate_json(ledger.read_text().splitlines()[0])
    assert (root / start.attempt_id).is_dir()
    model_outputs(monkeypatch, SMALL)
    mock_formal(monkeypatch, "PASS")
    assert run("--max-iterations", "2") == 0
    result, evaluations = one_result(root)
    events = [CampaignEvent.model_validate_json(line) for line in ledger.read_text().splitlines()]
    assert [event.event for event in events] == [
        "STARTED",
        "INTERRUPTED",
        "STARTED",
        "COMPLETED",
        "DECISION",
    ]
    assert events[0].attempt_id == events[1].attempt_id
    assert result.attempts_started == 2
    assert result.selected_candidate_ids == (evaluations[0].candidate_id,)
    assert result.selected_candidate_ids != (start.attempt_id,)


@pytest.mark.parametrize("mode", ["auto", "none"])
def test_feedback_visibility_fixed_budget(design, monkeypatch, mode):
    run, output, _ = design
    calls = model_outputs(monkeypatch, SMALL, SMALL, SAME_COST)
    mock_formal(monkeypatch, "PASS")
    assert run("--max-iterations", "3", "--feedback-mode", mode) == 0
    root = output / "trial-0"
    result, evaluations = one_result(root)
    assert result.attempts_started == 3
    assert result.stop_reason == "BUDGET_EXHAUSTED"
    assert result.status == "IMPROVEMENT"
    assert len(evaluations) == 2
    settings = ExperimentSettings.model_validate_json((root / "experiment.json").read_bytes())
    assert settings.feedback_mode == mode
    events = [json.loads(line) for line in Path(result.ledger.path).read_text().splitlines()]
    starts = [event for event in events if event["event"] == "STARTED"]
    assert starts[0]["learner_feedback_sha256"] is None
    assert all(
        event["feedback_mode"] == ("local" if mode == "auto" else "none") for event in starts
    )
    assert len(calls) == 6
    if mode == "none":
        assert all(event["learner_feedback_sha256"] is None for event in starts)
        assert all("No prior candidate evaluation." in prompt for _, prompt in calls)
    else:
        assert all(event["learner_feedback_sha256"] is not None for event in starts[1:])
    with pytest.raises(ValueError, match="source, inputs or settings changed"):
        run("--max-iterations", "3", "--feedback-mode", "none" if mode == "auto" else "auto")


def test_blinded_resume_does_not_receive_completed_lesson(design, monkeypatch):
    run, output, _ = design
    calls = model_outputs(monkeypatch, SMALL, SAME_COST)
    mock_formal(monkeypatch, "PASS")
    original = run_campaign.RTLOptCoordinator.run_one

    async def interrupt_after_first(self, **kwargs):
        if self.attempts_started:
            raise RuntimeError("interrupt between attempts")
        return await original(self, **kwargs)

    monkeypatch.setattr(run_campaign.RTLOptCoordinator, "run_one", interrupt_after_first)
    with pytest.raises(RuntimeError, match="interrupt between attempts"):
        run("--max-iterations", "2", "--feedback-mode", "none")
    monkeypatch.setattr(run_campaign.RTLOptCoordinator, "run_one", original)
    assert run("--max-iterations", "2", "--feedback-mode", "none") == 0
    result, evaluations = one_result(output / "trial-0")
    assert result.attempts_started == len(evaluations) == 2
    assert len(calls) == 4
    assert all("No prior candidate evaluation." in prompt for _, prompt in calls)
