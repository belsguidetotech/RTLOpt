"""API-free Experiment A rehearsal, never hardware or live inference evidence.

The production Academy Designer, OpenAI client, metering, reflective Learner,
and trial orchestration run unchanged. Only the HTTP transport and evaluation
backend are synthetic. Icarus cheap preflight runs when installed. Synthetic
formal/PPA fixtures exist solely to exercise the physical-feedback boundary.
"""

import json
from pathlib import Path

import pytest
import requests
from test_trial_executor import ORIGIN, SyntheticOperations

import research.trial_runtime as runtime
from agents.inference.client import OpenAICompatibleChat
from research.benchmark_harness import build_schedule
from research.trial_executor import TrialStore, digest

REPO = Path(__file__).resolve().parents[1]
PLAN = REPO / "configs/experiments/dac_sonnet_glm_counter12_pilot_v2.toml"


class SyntheticTransport:
    """Construct deterministic completions without contacting an API endpoint."""

    def __init__(self):
        self.calls = []
        self.generations = 0

    def post(self, url, **kwargs):
        body = kwargs["json"]
        role = "learner" if body["model"] == "z-ai/glm-5.3" else "designer"
        assert kwargs["headers"]["Authorization"] == f"Bearer SYNTHETIC_TEST_{role}_not_a_secret"
        # Persist no authorization headers, even in the in-memory test trace.
        self.calls.append({"url": url, "body": body, "timeout": kwargs["timeout"]})
        if body["model"] == "z-ai/glm-5.3":
            text = json.dumps(
                {
                    "diagnosis": "SYNTHETIC_TEST evaluator evidence supports no gain.",
                    "next_transformation": "Factor next-state logic and measure mux fanout.",
                    "risk": "Prove reset and hold behavior before any PPA claim.",
                }
            )
            provider = "wafer/us"
        elif body["max_tokens"] == 2048:
            text = "SYNTHETIC_TEST hypothesis: factor the combinational next-state logic."
            provider = "amazon-bedrock/global"
        else:
            self.generations += 1
            text = (
                "module verified_counter_12;\n"
                f"wire synthetic_attempt_{self.generations} = 1'b0;\n"
                "endmodule\n"
            )
            provider = "amazon-bedrock/global"
        payload = {
            "id": f"SYNTHETIC_TEST-{len(self.calls)}",
            "model": body["model"],
            "provider": provider,
            "usage": {"prompt_tokens": 30, "completion_tokens": 40, "total_tokens": 70},
            "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
        }

        class Response:
            status_code = 200

            def json(self):
                return payload

        return Response()


class RehearsalOperations(SyntheticOperations):
    """Real Designer and GLM, explicitly synthetic evaluator/physical service."""

    def __init__(self, tmp_path, store, frozen):
        super().__init__(tmp_path, store)
        self.task = store.task
        self.inference = frozen["inference"]
        self.learner = frozen["learner"]
        self.baseline = Path(self.context.baseline_report.path)
        self.stage_wall = self.task["max_eda_wall_seconds"] / (self.task["max_attempts"] * 4)

    def generate(self, root, feedback):
        self.counts["generate"] += 1
        self.feedback.append(feedback)
        return runtime.LiveOperations.generate(self, root, feedback)

    reflect = runtime.LiveOperations.reflect
    recover_reflection = runtime.LiveOperations.recover_reflection


@pytest.mark.parametrize("arm", ("single_shot", "local_feedback", "physical_feedback"))
def test_frozen_experiment_a_real_designer_glm_path_and_resume(arm, tmp_path, monkeypatch):
    """All arms use two isolated candidates; only permitted feedback crosses."""
    schedule = build_schedule(REPO, PLAN)
    task = next(task for task in schedule["tasks"] if task["arm"] == arm)
    store = TrialStore(tmp_path / "results", task, schedule["input_fingerprint_sha256"])
    transport = SyntheticTransport()

    def no_network(*_args, **_kwargs):
        pytest.fail("API-free rehearsal attempted real network access")

    monkeypatch.setattr(requests.Session, "post", no_network)
    monkeypatch.setenv("RTLOPT_LLM_API_KEY", "SYNTHETIC_TEST_designer_not_a_secret")
    monkeypatch.setenv("RTLOPT_LEARNER_API_KEY", "SYNTHETIC_TEST_learner_not_a_secret")
    monkeypatch.setattr(
        runtime,
        "OpenAICompatibleChat",
        lambda settings: OpenAICompatibleChat(settings, session=transport),
    )
    operations = RehearsalOperations(tmp_path, store, schedule["immutable_inputs"])
    result = runtime.execute_trial(store, operations, origin=ORIGIN)
    assert result["status"] == "COMPLETED", result["blockers"]
    assert result["evidence_origin"] == ORIGIN
    assert result["confirmatory_eligible"] is False
    assert result["any_verified_ppa_improvement"] is None
    assert result["physical_scoring_runs"] == 2  # Synthetic fixture runs only.
    assert operations.counts["generate"] == operations.counts["evaluate"] == 2
    assert operations.counts["physical"] == 2
    assert len({row["proposal_path"] for row in result["attempts"]}) == 2
    assert not any(row["cosmetic_repeat"] for row in result["attempts"])
    assert operations.feedback[0] is None

    role_calls = result["role_usage"]
    assert role_calls["designer"]["calls"] == 4
    learner_calls = [call for call in transport.calls if call["body"]["model"] == "z-ai/glm-5.3"]
    if arm == "single_shot":
        assert learner_calls == []
        assert operations.feedback[1] is None
        assert "learner" not in role_calls
    else:
        # Reflection is useful only before the second Designer decision.
        assert len(learner_calls) == role_calls["learner"]["calls"] == 1
        assert "UNVERIFIED_REFLECTIVE_STRATEGY" in operations.feedback[1]
        evidence = json.loads(learner_calls[0]["body"]["messages"][1]["content"])
        assert bool(evidence["physical_metric_deltas"]) == (arm == "physical_feedback")
        assert (evidence["stages"].get("physical_ppa") == "PASS") == (arm == "physical_feedback")
        source = result["attempts"][1]["feedback_source"]
        assert digest(Path(source["path"])) == source["sha256"]

    for call in transport.calls:
        body = call["body"]
        learner = body["model"] == "z-ai/glm-5.3"
        assert body["provider"]["only"] == ["wafer/us" if learner else "amazon-bedrock/global"]
        assert body["provider"]["allow_fallbacks"] is False
        assert ("seed" in body) == learner
        if learner:
            assert body["seed"] == 11
        assert call["timeout"] == 300
        assert call["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert result["model_calls"] == 4 + bool(learner_calls)
    assert result["budget_audited"]

    # A fresh ledger reader and process adapter must replay receipts, not APIs.
    counts = dict(operations.counts)
    calls = len(transport.calls)
    resumed_store = TrialStore(store.root, task, schedule["input_fingerprint_sha256"])
    resumed_operations = RehearsalOperations(tmp_path, resumed_store, schedule["immutable_inputs"])
    resumed = runtime.execute_trial(resumed_store, resumed_operations, origin=ORIGIN)
    assert resumed["status"] == "COMPLETED", resumed["blockers"]
    assert len(transport.calls) == calls
    assert not resumed_operations.counts
    assert dict(operations.counts) == counts
    assert resumed["model_calls"] == result["model_calls"]
    assert resumed["physical_scoring_runs"] == result["physical_scoring_runs"]
    assert all("SYNTHETIC_TEST" in p.read_text() for p in store.path.parent.glob("calls/*.json"))
