"""Academy RTL Evaluator agent: typed requests, deterministic EDA gate policy."""

from typing import Any

from academy.agent import Agent, action

from agents.evaluation_engine import EvaluationEngine
from agents.schemas import EvaluationRequest


class EvaluatorAgent(Agent):
    """Run one bounded RTL evaluation without loading a language model."""

    @action
    async def evaluate_candidate(
        self,
        request: dict[str, Any],
        candidate_root: str,
        testbench_top: str,
        success_marker: str,
        liberty: str | None = None,
        physical_comparison: str | None = None,
        physical_artifact_root: str | None = None,
        physical_pins: str | None = None,
    ) -> dict[str, Any]:
        """Evaluate candidate RTL using the policy and frozen reference hashes.
        The coordinator supplies the testbench oracle and EDA settings.
        A real EDA must use an approved sandbox/container."""
        parsed = EvaluationRequest.model_validate(request)
        result, report_path = await self.agent_run_sync(
            EvaluationEngine().evaluate,
            parsed,
            candidate_root=candidate_root,
            testbench_top=testbench_top,
            success_marker=success_marker,
            liberty=liberty,
            physical_comparison=physical_comparison,
            physical_artifact_root=physical_artifact_root,
            physical_pins=physical_pins,
        )
        return {
            "evaluation": result.model_dump(mode="json"),
            "report_path": str(report_path) if report_path is not None else None,
        }
