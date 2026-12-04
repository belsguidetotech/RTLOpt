"""Budget-driven orchestration with fake Academy handles; no inference or EDA."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agents.coordinator import CoordinatorError, IterationOutcome, RTLOptCoordinator
from agents.learning_engine import unscored_attempt_feedback
from agents.schemas import CandidateProposal


def _proposal(status="GENERATION_REJECTED"):
    digest = "a" * 64
    return CandidateProposal(
        candidate_id="0123456789ab",
        model="test-model",
        reference_module="mac",
        reference_rtl="golden.v",
        spec_path="spec.md",
        baseline_report="baseline.json",
        rtl_path="candidate.v",
        hypothesis="A fresh implementation",
        parent_sha256=digest,
        spec_sha256=digest,
        baseline_report_sha256=digest,
        candidate_sha256=digest,
        finish_reason="stop",
        repair_count=1,
        preflight_status="FAIL",
        preflight_error="candidate.v:16: syntax error",
        validation_errors=["candidate.v:16: syntax error"],
        status=status,
    )


def _campaign(outcomes):
    campaign = SimpleNamespace(_iterations_run=0, max_iterations=len(outcomes))
    seen = []

    async def run_one(**kwargs):
        seen.append(kwargs["feedback"])
        outcome = outcomes[campaign._iterations_run]
        campaign._iterations_run += 1
        return outcome

    campaign.run_one = run_one
    return campaign, seen


async def _learn(proposal, disposition, reason):
    return unscored_attempt_feedback(
        CandidateProposal.model_validate(proposal), disposition, reason
    )


def test_fixed_budget_recovers_rejected_unchanged_and_duplicate():
    rejected = IterationOutcome(_proposal(), None, None, "SKIPPED", "GENERATION_REJECTED")
    unchanged = IterationOutcome(
        _proposal("NO_CHANGE_PROPOSED"), None, None, "SKIPPED", "NO_CHANGE_PROPOSED"
    )
    repeated = IterationOutcome(
        _proposal("GENERATED_PREFLIGHT_PASSED"), None, None, "REPEATED", "Identical RTL seen"
    )
    sequence = [rejected, unchanged, repeated, rejected]
    campaign, seen = _campaign(sequence)
    learner = SimpleNamespace(learn_from_unscored_attempt=AsyncMock(side_effect=_learn))
    physical = AsyncMock()
    results = asyncio.run(
        RTLOptCoordinator.run_campaign(
            campaign,
            designer=object(),
            evaluator=object(),
            learner=learner,
            post_evaluation=physical,
            fixed_budget=True,
        )
    )
    assert results == sequence
    assert campaign._iterations_run == 4
    assert seen == [None] + [
        unscored_attempt_feedback(o.proposal, o.disposition, o.reason) for o in sequence[:-1]
    ]
    assert learner.learn_from_unscored_attempt.await_count == 4
    physical.assert_not_awaited()


def test_fixed_budget_preserves_blinded_feedback():
    rejected = IterationOutcome(_proposal(), None, None, "SKIPPED", "GENERATION_REJECTED")
    campaign, seen = _campaign([rejected, rejected])
    learner = SimpleNamespace(learn_from_unscored_attempt=AsyncMock())
    asyncio.run(
        RTLOptCoordinator.run_campaign(
            campaign,
            designer=object(),
            evaluator=object(),
            learner=learner,
            fixed_budget=True,
            feedback_mode="none",
        )
    )
    assert seen == [None, None]
    learner.learn_from_unscored_attempt.assert_not_awaited()


def test_adaptive_caller_preserves_early_stop():
    rejected = IterationOutcome(_proposal(), None, None, "SKIPPED", "GENERATION_REJECTED")
    campaign, _ = _campaign([rejected, rejected])
    results = asyncio.run(
        RTLOptCoordinator.run_campaign(
            campaign, designer=object(), evaluator=object(), learner=object()
        )
    )
    assert len(results) == 1


def test_mismatched_learner_feedback_fails_closed():
    rejected = IterationOutcome(_proposal(), None, None, "SKIPPED", "GENERATION_REJECTED")
    campaign, _ = _campaign([rejected, rejected])
    learner = SimpleNamespace(learn_from_unscored_attempt=AsyncMock(return_value="fake proof"))
    with pytest.raises(CoordinatorError, match="differs"):
        asyncio.run(
            RTLOptCoordinator.run_campaign(
                campaign,
                designer=object(),
                evaluator=object(),
                learner=learner,
                fixed_budget=True,
            )
        )
    assert campaign._iterations_run == 1


def test_fixed_budget_routes_only_verified_candidates_to_ppa():
    learning = SimpleNamespace(feedback_for_designer="Fix correctness")
    invalid = SimpleNamespace(overall_status="REJECTED")
    verified = SimpleNamespace(
        overall_status="VERIFIED",
        formal_equivalence=SimpleNamespace(status="PROVED"),
        stages={
            name: SimpleNamespace(status="PASS")
            for name in ("compilation", "functional_simulation", "generic_synthesis")
        },
    )
    sequence = [
        IterationOutcome(_proposal(), invalid, learning, "EVALUATED"),
        IterationOutcome(_proposal(), verified, learning, "EVALUATED"),
        IterationOutcome(_proposal(), verified, learning, "EVALUATED"),
    ]
    campaign, seen = _campaign(sequence)
    physical = AsyncMock(return_value="No routed gain; explore another structure")
    results = asyncio.run(
        RTLOptCoordinator.run_campaign(
            campaign,
            designer=object(),
            evaluator=object(),
            learner=object(),
            post_evaluation=physical,
            fixed_budget=True,
        )
    )
    assert results == sequence
    assert physical.await_count == 2
    assert seen == [None, "Fix correctness", "No routed gain; explore another structure"]


def test_rejection_feedback_is_bounded_and_not_a_ppa_claim():
    proposal = _proposal().model_copy(update={"validation_errors": ["x" * 5000]})
    feedback = unscored_attempt_feedback(proposal, "SKIPPED", "GENERATION_REJECTED")
    assert len(feedback) <= 2048
    assert "No new correctness proof or PPA result exists" in feedback
