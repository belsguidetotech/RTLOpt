"""Academy Learner Agent: evidence-backed feedback without re-running EDA."""

from typing import Any

from academy.agent import Agent, action

from agents.learning_engine import LearningEngine


class LearnerAgent(Agent):
    """Produce a bounded, reproducible lesson from a completed evaluation."""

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
