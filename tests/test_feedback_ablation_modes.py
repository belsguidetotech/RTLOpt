"""Proof of blinding semantics and equal physical scoring calls per arm."""

import asyncio
from types import SimpleNamespace

import pytest

from agents.coordinator import CoordinatorError, RTLOptCoordinator


def verified_evaluation():
    """Minimal correct-result fixture for the Coordinator's physical gate."""
    return SimpleNamespace(
        overall_status="VERIFIED",
        formal_equivalence=SimpleNamespace(status="PROVED"),
        stages={
            name: SimpleNamespace(status="PASS")
            for name in ("compilation", "functional_simulation", "generic_synthesis")
        },
    )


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
            evaluation=verified_evaluation(),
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
            disposition="EVALUATED",
            learning=SimpleNamespace(feedback_for_designer="L"),
            evaluation=verified_evaluation(),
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


def test_rejected_simulation_does_not_call_physical_and_recovers_locally():
    """A failed simulation spends an attempt, but never dispatches physical PPA."""
    c = object.__new__(RTLOptCoordinator)
    c._iterations_run = 0
    c.max_iterations = 2
    received = []
    routed = []

    async def fake_one(**kwargs):
        received.append(kwargs["feedback"])
        c._iterations_run += 1
        evaluation = verified_evaluation()
        if c._iterations_run == 1:
            evaluation.overall_status = "REJECTED"
            evaluation.formal_equivalence.status = "NOT_RUN"
            evaluation.stages["functional_simulation"].status = "FAIL"
            evaluation.stages["generic_synthesis"].status = "NOT_RUN"
        return SimpleNamespace(
            disposition="EVALUATED",
            evaluation=evaluation,
            learning=SimpleNamespace(feedback_for_designer="repair simulation"),
        )

    async def physical(outcome):
        routed.append(outcome.evaluation.overall_status)
        return "verified routed feedback"

    c.run_one = fake_one
    results = asyncio.run(
        c.run_campaign(
            designer=None,
            evaluator=None,
            learner=None,
            feedback_mode="physical",
            post_evaluation=physical,
        )
    )
    assert received == [None, "repair simulation"]
    assert routed == ["VERIFIED"]
    assert len(results) == 2


@pytest.mark.parametrize(
    "gate,formal_status",
    [
        ("compilation", "NOT_RUN"),
        ("functional_simulation", "NOT_RUN"),
        ("generic_synthesis", "PROVED"),
        ("formal_equivalence", "NOT_PROVEN"),
    ],
)
def test_failed_correctness_gate_never_dispatches_physical(gate, formal_status):
    """All four independent correctness gates prevent costly physical dispatch."""
    c = object.__new__(RTLOptCoordinator)
    c._iterations_run = 0
    c.max_iterations = 1
    dispatched = []

    async def one(**kwargs):
        c._iterations_run += 1
        ev = verified_evaluation()
        ev.overall_status = "REJECTED" if gate != "formal_equivalence" else "UNVERIFIED"
        ev.formal_equivalence.status = formal_status
        if gate != "formal_equivalence":
            ev.stages[gate].status = "FAIL"
        return SimpleNamespace(
            disposition="EVALUATED",
            evaluation=ev,
            learning=SimpleNamespace(feedback_for_designer="local correctness feedback"),
        )

    async def physical(outcome):
        dispatched.append(outcome)
        return "should not be used"

    c.run_one = one
    outcomes = asyncio.run(
        c.run_campaign(
            designer=None,
            evaluator=None,
            learner=None,
            feedback_mode="physical",
            post_evaluation=physical,
        )
    )
    assert len(outcomes) == 1
    assert dispatched == []


def test_blinded_no_feedback_arm_does_not_use_failed_trial_feedback():
    """Failed trials still consume attempt budget but cannot leak hints to the control arm."""
    c = object.__new__(RTLOptCoordinator)
    c._iterations_run = 0
    c.max_iterations = 2
    received = []
    dispatched = []

    async def one(**kwargs):
        received.append(kwargs["feedback"])
        c._iterations_run += 1
        ev = verified_evaluation()
        if c._iterations_run == 1:
            ev.overall_status = "REJECTED"
            ev.formal_equivalence.status = "NOT_RUN"
            ev.stages["functional_simulation"].status = "FAIL"
            ev.stages["generic_synthesis"].status = "NOT_RUN"
        return SimpleNamespace(
            disposition="EVALUATED",
            evaluation=ev,
            learning=SimpleNamespace(feedback_for_designer="private failure hints"),
        )

    async def physical(outcome):
        dispatched.append(outcome)
        return "physical score only"

    c.run_one = one
    asyncio.run(
        c.run_campaign(
            designer=None,
            evaluator=None,
            learner=None,
            feedback_mode="none",
            post_evaluation=physical,
        )
    )
    assert received == [None, None]
    assert len(dispatched) == 1
    assert dispatched[0].evaluation.overall_status == "VERIFIED"


def test_optional_reflection_only_changes_future_feedback():
    c = object.__new__(RTLOptCoordinator)
    c._iterations_run = 0
    c.max_iterations = 2
    received = []
    stages = []

    async def one(**kwargs):
        received.append(kwargs["feedback"])
        c._iterations_run += 1
        return SimpleNamespace(
            disposition="EVALUATED",
            learning=SimpleNamespace(feedback_for_designer="local"),
            evaluation=verified_evaluation(),
        )

    async def physical(_):
        return "physical evidence"

    async def reflect(_, feedback, physical_result):
        stages.append(physical_result)
        return feedback + " + reflection"

    c.run_one = one
    asyncio.run(
        c.run_campaign(
            designer=None,
            evaluator=None,
            learner=None,
            feedback_mode="physical",
            post_evaluation=physical,
            feedback_transform=reflect,
        )
    )
    assert received == [None, "physical evidence + reflection"]
    assert stages == [True, True]  # Summarize every evaluated attempt.


def test_rejected_local_candidate_skips_physical_but_reflects_local_error():
    c = object.__new__(RTLOptCoordinator)
    c._iterations_run = 0
    c.max_iterations = 2
    received = []
    called = []

    async def one(**kwargs):
        received.append(kwargs["feedback"])
        c._iterations_run += 1
        ev = verified_evaluation()
        if c._iterations_run == 1:
            ev.overall_status = "REJECTED"
            ev.stages["functional_simulation"].status = "FAIL"
        return SimpleNamespace(
            disposition="EVALUATED",
            learning=SimpleNamespace(feedback_for_designer="local error"),
            evaluation=ev,
        )

    async def physical(_):
        called.append("physical")
        return "physical score"

    async def reflect(_, feedback, is_physical):
        called.append(is_physical)
        return feedback + " / next tactic"

    c.run_one = one
    asyncio.run(
        c.run_campaign(
            designer=None,
            evaluator=None,
            learner=None,
            feedback_mode="physical",
            post_evaluation=physical,
            feedback_transform=reflect,
        )
    )
    assert received == [None, "local error / next tactic"]
    assert called == [
        False,
        "physical",
        True,
    ]  # Failure stayed local; final physical result was summarized.


def test_blinded_arm_never_uses_reflection():
    c = object.__new__(RTLOptCoordinator)
    c._iterations_run = 0
    c.max_iterations = 2
    received = []

    async def one(**kwargs):
        received.append(kwargs["feedback"])
        c._iterations_run += 1
        return SimpleNamespace(
            disposition="EVALUATED",
            evaluation=verified_evaluation(),
            learning=SimpleNamespace(feedback_for_designer="private local"),
        )

    async def physical(_):
        return "private physical"

    async def reflect(*_):
        raise AssertionError("No-feedback arm must not use the LLM Learner")

    c.run_one = one
    asyncio.run(
        c.run_campaign(
            designer=None,
            evaluator=None,
            learner=None,
            feedback_mode="none",
            post_evaluation=physical,
            feedback_transform=reflect,
        )
    )
    assert received == [None, None]


def test_novelty_duplicate_consumes_budget_without_ppa():
    c = object.__new__(RTLOptCoordinator)
    c._iterations_run = 0
    c.max_iterations = 2
    c.novelty_guard = True
    received = []

    async def one(**kwargs):
        received.append(kwargs["feedback"])
        c._iterations_run += 1
        return SimpleNamespace(disposition="REPEATED", learning=None)

    async def physical(_):
        raise AssertionError("Do not route repeated RTL to physical PPA")

    c.run_one = one
    outcomes = asyncio.run(
        c.run_campaign(
            designer=None,
            evaluator=None,
            learner=None,
            feedback_mode="physical",
            post_evaluation=physical,
        )
    )
    assert len(outcomes) == 2
    assert received[0] is None
    assert "NOVELTY" in received[1]
