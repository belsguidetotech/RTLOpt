"""Physical feedback must be consumed *before* the next Designer iteration."""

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


class FakeCampaign:
    max_iterations = 2

    def __init__(self):
        self._iterations_run = 0
        self.received = []

    async def run_one(self, *, designer, evaluator, learner, feedback):
        self.received.append(feedback)
        self._iterations_run += 1
        return SimpleNamespace(
            disposition="EVALUATED",
            learning=SimpleNamespace(feedback_for_designer="local only"),
            evaluation=verified_evaluation(),
        )


def test_verified_physical_feedback_precedes_next_designer():
    campaign = FakeCampaign()
    callback_calls = []

    async def physical(outcome):
        callback_calls.append(outcome)
        return "physical evidence grounded feedback"

    results = asyncio.run(
        RTLOptCoordinator.run_campaign(
            campaign,
            designer=None,
            evaluator=None,
            learner=None,
            initial_feedback="initial",
            post_evaluation=physical,
        )
    )
    assert len(results) == 2
    assert len(callback_calls) == 2
    assert campaign.received == ["initial", "physical evidence grounded feedback"]


def test_failed_physical_handoff_fails_closed():
    campaign = FakeCampaign()

    async def missing(_):
        return ""

    with pytest.raises(CoordinatorError, match="no verified Learner feedback"):
        asyncio.run(
            RTLOptCoordinator.run_campaign(
                campaign,
                designer=None,
                evaluator=None,
                learner=None,
                post_evaluation=missing,
            )
        )
    assert campaign._iterations_run == 1


def test_local_only_loop_keeps_existing_feedback_behavior():
    campaign = FakeCampaign()
    asyncio.run(
        RTLOptCoordinator.run_campaign(campaign, designer=None, evaluator=None, learner=None)
    )
    assert campaign.received == [None, "local only"]
