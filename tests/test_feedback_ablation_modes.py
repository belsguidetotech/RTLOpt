"""Proof of blinding semantics and equal physical scoring calls per arm."""

import asyncio
from types import SimpleNamespace

import pytest

from agents.coordinator import CoordinatorError, RTLOptCoordinator


def exercise(mode, *, callback=True, initial=None):
    c = object.__new__(RTLOptCoordinator)
    c._iterations_run = 0
    c.max_iterations = 2
    observed = []
    scored = []

    async def fake_one(**kwargs):
        observed.append(kwargs["feedback"])
        c._iterations_run += 1
        return SimpleNamespace(
            disposition="EVALUATED",
            learning=SimpleNamespace(feedback_for_designer=f"local-{c._iterations_run}"),
        )

    async def physical(outcome):
        scored.append(outcome)
        return f"physical-{len(scored)}"

    c.run_one = fake_one
    results = asyncio.run(
        c.run_campaign(
            designer=None,
            evaluator=None,
            learner=None,
            initial_feedback=initial,
            feedback_mode=mode,
            post_evaluation=physical if callback else None,
        )
    )
    return observed, scored, results


@pytest.mark.parametrize(
    "mode,expected",
    [("none", [None, None]), ("local", [None, "local-1"]), ("physical", [None, "physical-1"])],
)
def test_equal_scoring_but_blinded_feedback(mode, expected):
    actual, scored, results = exercise(mode)
    assert actual == expected
    assert len(scored) == len(results) == 2


def test_original_auto_with_physical_callback():
    assert exercise("auto")[0] == [None, "physical-1"]


def test_original_auto_without_callback():
    assert exercise("auto", callback=False)[0] == [None, "local-1"]


def test_physical_requires_scoring_callback():
    with pytest.raises(CoordinatorError, match="requires"):
        exercise("physical", callback=False)


@pytest.mark.parametrize("mode", ["none", "local"])
def test_blinded_arms_refuse_initial_learning(mode):
    with pytest.raises(CoordinatorError, match="blinded arm"):
        exercise(mode, initial="unfair-route-feedback")


def test_physical_requires_nonempty_postroute_feedback():
    c = object.__new__(RTLOptCoordinator)
    c._iterations_run = 0
    c.max_iterations = 1

    async def one(**kwargs):
        c._iterations_run += 1
        return SimpleNamespace(
            disposition="EVALUATED", learning=SimpleNamespace(feedback_for_designer="L")
        )

    async def bad_callback(outcome):
        return ""

    c.run_one = one
    with pytest.raises(CoordinatorError, match="no verified Learner feedback"):
        asyncio.run(
            c.run_campaign(
                designer=None,
                evaluator=None,
                learner=None,
                post_evaluation=bad_callback,
                feedback_mode="physical",
            )
        )
