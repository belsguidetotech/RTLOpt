"""Exercise the full campaign with stubbed inference and hosted physical worker."""

import asyncio
import importlib
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from agents import run_campaign
from agents.designer import sha256_text
from agents.evaluation_tools import CandidateToolAdapter
from agents.inference.client import OpenAICompatibleChat
from agents.physical_selection import classify_worker_result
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
from scripts.physical.ppa_report import GATES, PROFILES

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
    for env in tuple(os.environ):
        if env.startswith("RTLOPT_"):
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
        calls.append((self.settings.model, self.settings.seed, user_prompt))
        if self.settings.model == "mock/learner":
            text = json.dumps(
                {
                    "diagnosis": "Measured and local evidence must remain distinct.",
                    "next_transformation": "Try a different structural simplification.",
                    "risk": "Prove exact equivalence before physical evaluation.",
                }
            )
        elif "Propose ONE concrete" in user_prompt:
            text = json.dumps(
                {
                    "transformation": "Remove redundant carry logic while preserving output.",
                    "obligation_ids": ["INTERFACE", "BEHAVIOR"],
                    "expected_ppa_effect_unverified": "May reduce combinational area.",
                    "correctness_risks": "Carry behavior must remain identical for all inputs.",
                    "verification_plan": "Run the frozen testbench and formal equivalence.",
                }
            )
        else:
            text = next(stream)
        return (
            text,
            "stop",
            {
                "model_requested": self.settings.model,
                "seed_requested": self.settings.seed,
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


def enable_full_campaign(design, monkeypatch):
    """Only remote GitHub execution is mocked; the campaign, local EDA and Learner are real."""
    _, output, manifest = design
    root = output.parent
    source = run_campaign._source_identity()
    monkeypatch.setattr(run_campaign, "REPO_ROOT", root)
    monkeypatch.setattr(run_campaign, "_source_identity", lambda: source)
    for name, value in {
        "RTLOPT_LLM_API_KEY": "offline-test-token",
        "RTLOPT_LEARNER_API_KEY": "offline-test-token",
        "RTLOPT_LEARNER_MODEL": "mock/learner",
        "RTLOPT_LEARNER_BASE_URL": "http://localhost:43211/v1",
        "RTLOPT_LEARNER_MAX_TOKENS": "1024",
        "RTLOPT_LEARNER_TIMEOUT": "10",
        "RTLOPT_LEARNER_SEND_SEED": "1",
        "RTLOPT_LEARNER_TEMPERATURE": "0.1",
        "RTLOPT_LEARNER_SEED": "29",
    }.items():
        monkeypatch.setenv(name, value)
    pins = root / "pins.toml"
    pins.write_text("# mocked physical worker pins\n")
    monkeypatch.setattr(run_campaign, "validate_design_contract", lambda *a, **k: {"fixture": True})
    physical_calls = []

    class FakePhysical:
        def __init__(self, config):
            self.config = config

        def run(self, **kwargs):
            config = self.config
            proposal = CandidateProposal.model_validate_json(config.proposal.read_bytes())
            path = config.proposal.parent / "physical_automation" / "ppa_results.json"
            if path.exists():
                report = json.loads(path.read_text())
                ref = run_campaign.artifact_ref(path)
                return {
                    "result_path": ref.path,
                    "result_sha256": ref.sha256,
                    "physical_selection": classify_worker_result(report),
                }
            physical_calls.append(proposal.candidate_id)
            report = {
                "schema_version": "rtlrecipe.ppa_result.v1",
                "status": "PASS",
                "verification_status": "PASS",
                "gates": dict.fromkeys(GATES, "PASS"),
                "evidence_level": "worker_validated_results_only",
                "energy": {"status": "NOT_MEASURED"},
                "physical_profile": "combinational_io",
                "settings_sha256": "a" * 64,
                "verification_sha256": "b" * 64,
                "manifest_sha256": "c" * 64,
                "candidate_rtl_sha256": proposal.candidate_sha256,
                "golden_rtl_sha256": proposal.parent_sha256,
                "design_manifest_sha256": run_campaign.artifact_ref(manifest).sha256,
                "design_id": "unseen-muxless",
                "run_id": str(len(physical_calls)),
                "run_attempt": 1,
                "metrics": {
                    name: {
                        "status": "COMPARABLE",
                        "endpoint": "post_route",
                        "unit": "fixture",
                        "settings_sha256": "a" * 64,
                        "baseline": 10,
                        "candidate": 10,
                        "absolute_change": 0,
                        "relative_change_pct": 0,
                    }
                    for name in PROFILES["combinational_io"]
                },
            }
            ref = run_campaign._write_json(path, report)
            return {
                "result_path": ref.path,
                "result_sha256": ref.sha256,
                "physical_selection": classify_worker_result(report),
            }

    monkeypatch.setattr(run_campaign, "PhysicalAutomation", FakePhysical)
    args = (
        "--physical-pins",
        str(pins),
        "--physical-github-repo",
        "test/repo",
        "--physical-branch",
        "physical/test",
        "--physical-allow-git-push",
        "--seeds",
        "11",
        "--max-iterations",
        "2",
    )
    return args, physical_calls


def test_full_campaign_requires_physical_pins(design):
    run, _, _ = design
    with pytest.raises(ValueError, match="physical-pins"):
        run("--max-iterations", "2")


def test_full_campaign_llm_physical_feedback_chain(design, monkeypatch):
    run, output, _ = design
    args, physical_calls = enable_full_campaign(design, monkeypatch)
    calls = model_outputs(monkeypatch, SMALL, SAME_COST)
    mock_formal(monkeypatch, "PASS")
    assert run(*args) == 0
    root = output / "trial-11"
    result, evaluations = one_result(root)
    assert result.attempts_started == 2
    assert len(evaluations) == 2
    assert len(physical_calls) == 2
    assert result.selected_candidate_ids == ()  # results-only evidence cannot promote
    assert result.schema_version == "rtlrecipe.result.v2"
    assert result.campaign_status == "COMPLETE"
    assert result.status == "NO_GAIN"
    assert result.measured_candidate_count == 2
    assert result.measured_summary["equal_metric_vectors"]
    receipts = list(root.rglob("*-physical.json"))
    assert len(receipts) == 2
    ledger = [json.loads(line) for line in Path(result.ledger.path).read_text().splitlines()]
    starts = [event for event in ledger if event["event"] == "STARTED"]
    first = json.loads(
        (root / starts[0]["attempt_id"] / "reflections/trial-11-physical.json").read_text()
    )
    assert first["status"] == "REFLECTION_ACCEPTED"
    assert first["physical_result_sha256"]
    assert first["feedback_sha256"] == starts[1]["learner_feedback_sha256"]
    second_context = root / starts[1]["attempt_id"] / "optimization_context.json"
    assert (
        run_campaign.artifact_ref(second_context).sha256 == starts[1]["optimization_context_sha256"]
    )
    context = json.loads(second_context.read_text())
    assert context["latest_attempt"]["candidate_id"] == starts[0]["attempt_id"]
    assert context["latest_attempt"]["physical_metrics"]
    assert context["latest_attempt"]["strategy_unverified"]
    settings = ExperimentSettings.model_validate_json((root / "experiment.json").read_text())
    assert settings.behavioral_contract is not None
    assert context["behavioral_contract_sha256"] == settings.behavioral_contract.sha256
    for path in root.rglob("proposal.json"):
        hypothesis = json.loads(CandidateProposal.model_validate_json(path.read_text()).hypothesis)
        assert hypothesis["obligation_ids"] == ["INTERFACE", "BEHAVIOR"]
        assert hypothesis["verification_plan"]
    learner = [call for call in calls if call[0] == "mock/learner"]
    assert len(learner) == 2
    assert all(seed == 29 for _, seed, _ in learner)
    assert all("worker_validated_physical_ppa" in prompt for _, _, prompt in learner)
    assert all(seed == 11 for model, seed, _ in calls if model == "mock/rtl")
    assert (root / "ppa_report.md").is_file()
    assert run(*args) == 0  # completed campaign reads immutable evidence only
    assert len(physical_calls) == 2


@pytest.mark.parametrize("formal", ["FAIL", "TIMEOUT", "UNAVAILABLE"])
def test_full_campaign_failed_formal_skips_ppa_but_reflects(design, monkeypatch, formal):
    run, output, _ = design
    args, physical_calls = enable_full_campaign(design, monkeypatch)
    calls = model_outputs(monkeypatch, SMALL, SAME_COST)
    mock_formal(monkeypatch, formal)
    assert run(*args) == 0
    result, evaluations = one_result(output / "trial-11")
    assert result.attempts_started == len(evaluations) == 2
    assert physical_calls == []
    assert result.selected_candidate_ids == ()
    learner = [prompt for model, _, prompt in calls if model == "mock/learner"]
    assert len(learner) == 2
    assert all('"physical_ppa": "NOT_MEASURED"' in prompt for prompt in learner)
    assert all(formal in prompt for prompt in learner)


def test_recovery_reuses_physical_result_and_reflection(design, monkeypatch):
    run, output, _ = design
    args, physical_calls = enable_full_campaign(design, monkeypatch)
    calls = model_outputs(monkeypatch, SMALL, SAME_COST)
    mock_formal(monkeypatch, "PASS")
    original = run_campaign._write_json

    def interrupt(path, payload):
        if Path(path).name == "result.json":
            raise RuntimeError("interrupted before final receipt")
        return original(path, payload)

    monkeypatch.setattr(run_campaign, "_write_json", interrupt)
    with pytest.raises(RuntimeError, match="interrupted"):
        run(*args)
    assert len(physical_calls) == 2
    count = len(calls)
    monkeypatch.setattr(run_campaign, "_write_json", original)
    assert run(*args) == 0
    assert len(physical_calls) == 2
    assert len(calls) == count
    assert "Campaign status: COMPLETE" in (output / "trial-11/ppa_report.md").read_text()
