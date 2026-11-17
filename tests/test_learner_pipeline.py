"""Agentic learning runs on final successful and failed evaluations."""

import asyncio
from types import SimpleNamespace as NS

import pytest

from agents.coordinator import CoordinatorError, RTLOptCoordinator


def make_coordinator(*, max_iterations=1, status="REJECTED"):
    c = object.__new__(RTLOptCoordinator)
    c._iterations_run = 0
    c.max_iterations = max_iterations
    calls = []

    async def one(**kwargs):
        calls.append(kwargs.get("feedback"))
        c._iterations_run += 1
        stages = {
            "compilation": NS(status="PASS"),
            "functional_simulation": NS(status="FAIL" if status == "REJECTED" else "PASS"),
            "generic_synthesis": NS(status="NOT_RUN" if status == "REJECTED" else "PASS"),
        }
        return NS(
            disposition="EVALUATED",
            evaluation=NS(
                overall_status=status,
                formal_equivalence=NS(status="NOT_RUN" if status == "REJECTED" else "PROVED"),
                stages=stages,
            ),
            learning=NS(feedback_for_designer="Deterministic finding."),
        )

    c.run_one = one
    return c, calls


@pytest.mark.parametrize("status", ["REJECTED", "VERIFIED"])
def test_one_attempt_still_writes_llm_summary(status):
    coordinator, received = make_coordinator(status=status)
    summarized = []

    async def transform(outcome, feedback, is_physical):
        summarized.append((outcome.evaluation.overall_status, feedback, is_physical))
        return feedback + " LLM analysis."

    asyncio.run(
        coordinator.run_campaign(
            designer=None,
            evaluator=None,
            learner=None,
            feedback_mode="local",
            feedback_transform=transform,
        )
    )
    assert received == [None]
    assert summarized == [(status, "Deterministic finding.", False)]


def test_seeded_local_recovery_passes_prior_llm_feedback_to_designer():
    coordinator, received = make_coordinator(max_iterations=2, status="REJECTED")
    summarized = []

    async def transform(outcome, feedback, is_physical):
        summarized.append(feedback)
        return feedback + " [LLM lesson]"

    asyncio.run(
        coordinator.run_campaign(
            designer=None,
            evaluator=None,
            learner=None,
            initial_feedback="Past attempt's hash-checked reflection.",
            feedback_mode="local_seeded",
            feedback_transform=transform,
        )
    )
    assert received == [
        "Past attempt's hash-checked reflection.",
        "Deterministic finding. [LLM lesson]",
    ]
    assert len(summarized) == 2


def test_unseeded_local_mode_rejects_prior_learning():
    coordinator, _ = make_coordinator()
    with pytest.raises(CoordinatorError, match="blinded arm"):
        asyncio.run(
            coordinator.run_campaign(
                designer=None,
                evaluator=None,
                learner=None,
                initial_feedback="prior feedback",
                feedback_mode="local",
            )
        )


def test_seeded_mode_must_be_initialized():
    coordinator, _ = make_coordinator()
    with pytest.raises(CoordinatorError, match="requires hash-verified"):
        asyncio.run(
            coordinator.run_campaign(
                designer=None,
                evaluator=None,
                learner=None,
                feedback_mode="local_seeded",
            )
        )
