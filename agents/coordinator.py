"""Bounded RTLOpt Designer -> Evaluator -> Learner coordination.
The orchestration can be unit-tested with fake agent handles.
The runnable entry point owns Academy Manager lifecycle and explicit expensive-run consent."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agents.candidate_handoff import EVALUATABLE_STATUSES, build_evaluation_request
from agents.context import sha256_file
from agents.schemas import (
    CandidateProposal,
    DesignContext,
    EvaluationPolicy,
    EvaluationResult,
    LearningRecord,
)


class CoordinatorError(RuntimeError):
    """An agent response or persisted artifact violates the campaign contract."""


@dataclass(frozen=True)
class IterationOutcome:
    proposal: CandidateProposal
    evaluation: EvaluationResult | None
    learning: LearningRecord | None
    disposition: str
    reason: str | None = None


class RTLOptCoordinator:
    """Keep polict out of model-generated messages and enforce iteration limits."""

    def __init__(
        self,
        *,
        campaign_id: str,
        context: DesignContext,
        policy: EvaluationPolicy,
        output_dir: str | Path,
        testbench_top: str,
        success_marker: str,
        liberty: str | None = None,
        max_iterations: int = 3,
    ) -> None:
        if not 1 <= max_iterations <= 100:
            raise ValueError("max_iterations must be between 1 and 100")
        if not testbench_top.strip() or not success_marker:
            raise ValueError("A fixed testbench top and success marker are required")
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", campaign_id) is None:
            raise ValueError("Campaign ID must be a safe EvaluationID")
        self.campaign_id = campaign_id
        self.context = context
        self.policy = policy
        self.output_dir = Path(output_dir).resolve()
        frozen_benchmark_root = Path(context.manifest.path).resolve().parent
        if self.output_dir.is_relative_to(
            frozen_benchmark_root
        ) or frozen_benchmark_root.is_relative_to(self.output_dir):
            raise ValueError("Output directory must not overlap the frozen benchmark")
        self.testbench_top = testbench_top
        self.success_marker = success_marker
        self.liberty = liberty
        self.max_iterations = max_iterations
        liberty_hash = sha256_file(Path(liberty)) if liberty is not None else None
        campaign_settings = {
            "design_context": context.model_dump(mode="json"),
            "policy": policy.model_dump(mode="json"),
            "testbench_top": testbench_top,
            "success_marker": success_marker,
            "liberty_sha256": liberty_hash,
        }
        self._campaign_signature = hashlib.sha256(
            json.dumps(campaign_settings, sort_keys=True).encode("utf-8")
        ).hexdigest()
        self._seen_candidate_hashes: set[str] = set()
        self._iterations_run = 0
        ledger = self.output_dir / f"{self.campaign_id}.jsonl"
        if ledger.is_symlink():
            raise CoordinatorError("Campaign ledger symlinks are not allowed")
        if ledger.is_file():
            for line in ledger.read_text(encoding="utf-8").splitlines():
                entry = json.loads(line)
                if (
                    entry.get("campaign_id") != self.campaign_id
                    or entry.get("campaign_signature") != self._campaign_signature
                ):
                    raise CoordinatorError("Campaign ledger settings differ from the current run")
                if entry.get("event") == "STARTED":
                    self._iterations_run += 1
                elif entry.get("event") == "COMPLETED":
                    self._seen_candidate_hashes.add(entry["candidate_sha256"])
                else:
                    raise CoordinatorError("Unrecognized campaign ledger event")
        self.best_candidate_id = None
        self.best_metrics = None

    def _append_event(self, entry: dict[str, Any]) -> None:
        """Append one audit entry without altering any prev campaign record."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        ledger = self.output_dir / f"{self.campaign_id}.jsonl"
        entry = {
            "campaign_id": self.campaign_id,
            "campaign_signature": self._campaign_signature,
            "iteration": self._iterations_run,
            **entry,
        }
        with ledger.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")

    def _record(self, outcome: IterationOutcome) -> None:
        """Record a completed attempt; started already consumed its budget."""
        self._append_event(
            {
                "event": "COMPLETED",
                "candidate_id": outcome.proposal.candidate_id,
                "candidate_sha256": outcome.proposal.candidate_sha256,
                "designer_status": outcome.proposal.status,
                "disposition": outcome.disposition,
                "reason": outcome.reason,
                "evaluation_id": outcome.evaluation.evaluation_id if outcome.evaluation else None,
                "evaluation_status": outcome.evaluation.overall_status
                if outcome.evaluation
                else None,
                "learning_id": outcome.learning.evaluation_id if outcome.learning else None,
            }
        )

    def _update_best_candidate(self, candidate_id: str, metrics: dict):
        """
        Update tracking of the best Pareto-optimal candidate so far.
        Use the 'area' metric as an example to compare.
        """
        if metrics.get("status") == "VERIFIED":
            area = metrics.get("area")
            if area is not None:
                if self.best_metrics is None or area < self.best_metrics.get("area", float("inf")):
                    self.best_metrics = metrics
                    self.best_candidate_id = candidate_id

    def evaluate_candidate(self, candidate):
        metrics = super().evaluate_candidate(candidate)
        self._update_best_candidate(candidate.id, metrics)
        return metrics

    async def run_one(
        self,
        *,
        designer: Any,
        evaluator: Any,
        learner: Any,
        feedback: str | None = None,
    ) -> IterationOutcome:
        """Run at most one generated candidate through independent agents."""
        if self._iterations_run >= self.max_iterations:
            raise CoordinatorError("Campaign iteration budget exhausted")
        self._iterations_run += 1
        self._append_event({"event": "STARTED"})
        if len(self.context.golden_rtl_files) != 1 or self.context.specification is None:
            raise CoordinatorError("Designer requires a single RTL file and a specification")
        generated = await designer.generate_verilog(
            rtl_path=self.context.golden_rtl_files[0].path,
            spec_path=self.context.specification.path,
            report_path=self.context.baseline_report.path,
            output_dir=str(self.output_dir),
            learner_feedback=feedback,
        )
        proposal = CandidateProposal.model_validate(generated)
        attempt_root = (self.output_dir / proposal.candidate_id).resolve()
        if attempt_root.parent != self.output_dir:
            raise CoordinatorError("Generated candidate escaped campaign output directory")
        proposal_path = attempt_root / "proposal.json"
        if not proposal_path.is_file():
            raise CoordinatorError("Designer did not persist proposal.json")
        on_disk = CandidateProposal.model_validate_json(proposal_path.read_text(encoding="utf-8"))
        if on_disk != proposal:
            raise CoordinatorError("Designer response does not match persisted proposal")
        if proposal.status not in EVALUATABLE_STATUSES:
            outcome = IterationOutcome(proposal, None, None, "SKIPPED", proposal.status)
            self._record(outcome)
            return outcome
        if proposal.candidate_sha256 in self._seen_candidate_hashes:
            outcome = IterationOutcome(proposal, None, None, "REPEATED", "Identical RTL seen")
            self._record(outcome)
            return outcome
        self._seen_candidate_hashes.add(proposal.candidate_sha256)
        request, root = build_evaluation_request(
            proposal_path,
            context=self.context,
            policy=self.policy,
            campaign_id=self.campaign_id,
            evaluation_id=f"{proposal.candidate_id}-eval",
        )
        evaluated = await evaluator.evaluate_candidate(
            request=request.model_dump(mode="json"),
            candidate_root=str(root),
            testbench_top=self.testbench_top,
            success_marker=self.success_marker,
            liberty=self.liberty,
        )
        evaluation = EvaluationResult.model_validate(evaluated["evaluation"])
        if evaluation.request != request:
            raise CoordinatorError("Evaluator changed the frozen request or evaluation identity")
        report_path = evaluated.get("report_path")
        if report_path is None:
            outcome = IterationOutcome(
                proposal, evaluation, None, "INVALID_INPUT", "Evaluator wrote no report"
            )
            self._record(outcome)
            return outcome
        report_file = Path(report_path).resolve(strict=True)
        expected_report = root / "evaluations" / request.evaluation_id / "evaluation.json"
        if report_file != expected_report:
            raise CoordinatorError("Evaluator report path escaped the attempt")
        persisted_evaluation = EvaluationResult.model_validate_json(
            report_file.read_text(encoding="utf-8")
        )
        if evaluation != persisted_evaluation:
            raise CoordinatorError("Evaluator response differs from persisted report")
        learned = await learner.learn_from_evaluation(
            proposal_path=str(proposal_path),
            evaluation_path=str(report_file),
            candidate_root=str(root),
        )
        learning = LearningRecord.model_validate(learned["learning"])
        if (learning.evaluation_id, learning.candidate_id, learning.campaign_id) != (
            evaluation.evaluation_id,
            evaluation.candidate_id,
            evaluation.campaign_id,
        ):
            raise CoordinatorError("Learner response references the wrong evaluation")

        expected_comparisons = {
            name: comparison.absolute_change
            for name, comparison in (
                evaluation.ppa_comparison.metrics.items() if evaluation.ppa_comparison else ()
            )
            if comparison.status == "COMPARABLE" and comparison.absolute_change is not None
        }
        if (
            learning.evaluation_status != evaluation.overall_status
            or learning.formal_status != evaluation.formal_equivalence.status
            or learning.stage_statuses
            != {name: stage.status for name, stage in evaluation.stages.items()}
            or learning.comparable_ppa_changes != expected_comparisons
            or learning.hypothesis != proposal.hypothesis
        ):
            raise CoordinatorError("Learner altered evidence-derived statuses or PPA results")
        record_file = Path(learned["record_path"]).resolve(strict=True)
        expected_learning = root / "learning" / evaluation.evaluation_id / "learning.json"
        if record_file != expected_learning:
            raise CoordinatorError("Learner record path escaped the attempt")
        if sha256_file(report_file) != learning.evaluation.sha256:
            raise CoordinatorError("Learner references changed evaluation evidence")
        if learning != LearningRecord.model_validate_json(record_file.read_text(encoding="utf-8")):
            raise CoordinatorError("Learner response differs from persisted learning record")
        outcome = IterationOutcome(proposal, evaluation, learning, "EVALUATED")
        self._record(outcome)
        return outcome

    async def run_campaign(
        self, *, designer: Any, evaluator: Any, learner: Any
    ) -> list[IterationOutcome]:
        """Bounded feedback loop; stop if designer cannot provide a new candidate."""
        outcomes: list[IterationOutcome] = []
        feedback: str | None = None
        while self._iterations_run < self.max_iterations:
            outcome = await self.run_one(
                designer=designer, evaluator=evaluator, learner=learner, feedback=feedback
            )
            outcomes.append(outcome)
            if outcome.disposition != "EVALUATED" or outcome.learning is None:
                break
            feedback = outcome.learning.feedback_for_designer
        return outcomes
