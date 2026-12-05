"""Academy Learner Agent: evidence-backed feedback without re-running EDA."""

from typing import Any

from academy.agent import Agent, action

from agents.learning_engine import LearningEngine, unscored_attempt_feedback
from agents.schemas import CandidateProposal


class LearnerAgent(Agent):
    """Produce a bounded, reproducible lesson from a completed evaluation."""

    @action
    async def learn_from_unscored_attempt(
        self, proposal: dict[str, Any], disposition: str, reason: str | None
    ) -> str:
        """Analyze a rejected or redundant proposal without inventing proof or PPA."""
        return unscored_attempt_feedback(
            CandidateProposal.model_validate(proposal), disposition, reason
        )

    @action
    async def learn_from_evaluation(
        self,
        proposal_path: str,
        evaluation_path: str,
        candidate_root: str,
    ) -> dict[str, Any]:
        record, record_file = await self.agent_run_sync(
            LearningEngine().learn,
            proposal_path=proposal_path,
            evaluation_path=evaluation_path,
            candidate_root=candidate_root,
        )
        return {
            "learning": record.model_dump(mode="json"),
            "record_path": str(record_file),
        }
