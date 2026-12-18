"""Bounded RTLOpt Designer -> Evaluator -> Learner coordination.
The orchestration can be unit-tested with fake agent handles.
The runnable entry point owns Academy Manager lifecycle and explicit expensive-run consent."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable
from uuid import uuid4

from agents.candidate_handoff import EVALUATABLE_STATUSES, build_evaluation_request
from agents.context import artifact_ref, sha256_file
from agents.learning_engine import LearningEngine, unscored_attempt_feedback
from agents.physical_selection import classify_physical_evaluation, pareto_front
from agents.rtl_novelty import cosmetic_fingerprint, find_cosmetic_duplicate
from agents.schemas import (
    ArtifactRef,
    CampaignEvent,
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
    proposal: CandidateProposal | None
    evaluation: EvaluationResult | None
    learning: LearningRecord | None
    disposition: str
    reason: str | None = None


@dataclass(frozen=True)
class PhysicalAttachment:
    evaluation: EvaluationResult
    learning: LearningRecord
    disposition: str
    pareto_candidate_ids: tuple[str, ...]
    already_attached: bool = False


class RTLOptCoordinator:
    """Coordinate immutable evaluations, learning, and conservative PPA selection."""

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
        novelty_guard: bool = False,
        continue_after_inference_failure: bool = False,
        inference_policy_sha256: str | None = None,
        experiment_sha256: str | None = None,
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
        self.novelty_guard = novelty_guard
        self.continue_after_inference_failure = continue_after_inference_failure
        liberty_hash = sha256_file(Path(liberty)) if liberty is not None else None
        campaign_settings = {
            "runtime": "rtlrecipe.coordinator.v2",
            "experiment_sha256": experiment_sha256,
            "design_context": context.model_dump(mode="json"),
            "policy": policy.model_dump(mode="json"),
            "testbench_top": testbench_top,
            "success_marker": success_marker,
            "liberty_sha256": liberty_hash,
        }
        if inference_policy_sha256 is not None or continue_after_inference_failure:
            campaign_settings["inference_policy_sha256"] = inference_policy_sha256
            campaign_settings["continue_after_inference_failure"] = continue_after_inference_failure
        if novelty_guard:
            campaign_settings["novelty_guard"] = True
        self._campaign_signature = hashlib.sha256(
            json.dumps(campaign_settings, sort_keys=True).encode("utf-8")
        ).hexdigest()
        self._seen_candidate_hashes: set[str] = set()
        self._iterations_run = 0
        self._experiment_sha256 = experiment_sha256
        self.events: list[dict[str, Any]] = []
        self._physical_attachments: dict[str, dict[str, Any]] = {}
        self._physical_entries: list[dict[str, Any]] = []
        ledger = self.output_dir / f"{self.campaign_id}.jsonl"
        if ledger.is_symlink():
            raise CoordinatorError("Campaign ledger symlinks are not allowed")
        if ledger.is_file():
            for line in ledger.read_text(encoding="utf-8").splitlines():
                entry = json.loads(line)
                CampaignEvent.model_validate(entry)
                self.events.append(entry)
                if (
                    entry.get("campaign_id") != self.campaign_id
                    or entry.get("campaign_signature") != self._campaign_signature
                ):
                    raise CoordinatorError("Campaign ledger settings differ from the current run")
                if entry.get("event") == "STARTED":
                    self._iterations_run += 1
                elif entry.get("event") == "COMPLETED":
                    if entry.get("disposition") == "EVALUATED":
                        self._seen_candidate_hashes.add(entry["candidate_sha256"])
                    if experiment_sha256 is not None:
                        self.read_outcome(entry)
                elif entry.get("event") == "PHYSICAL_EVALUATION_ATTACHED":
                    evaluation_id = entry.get("evaluation_id")
                    if (
                        not isinstance(evaluation_id, str)
                        or evaluation_id in self._physical_attachments
                    ):
                        raise CoordinatorError("Duplicated or invalid attached evaluation ID")
                    for name in ("evaluation", "learning", "proposal"):
                        ref = entry.get(name)
                        if not isinstance(ref, dict) or not isinstance(ref.get("path"), str):
                            raise CoordinatorError(f"Missing attached {name} reference")
                        target = Path(ref["path"])
                        if (
                            target.is_symlink()
                            or not target.is_file()
                            or sha256_file(target) != ref.get("sha256")
                        ):
                            raise CoordinatorError(f"Attached {name} evidence has changed")
                    try:
                        persisted = EvaluationResult.model_validate_json(
                            Path(entry["evaluation"]["path"]).read_text(encoding="utf-8")
                        )
                    except (OSError, ValueError) as exc:
                        raise CoordinatorError(
                            f"Invalid attached evaluation report: {exc}"
                        ) from exc
                    expected_selection = classify_physical_evaluation(persisted).as_dict()
                    stored_selection = entry.get("selection")
                    # A released selector mistakenly looked for `power_mw` in
                    # ppa_comparison.metrics, while the ingester writes
                    # `estimated_power_mw`. Preserve exact legacy events as
                    # non-promotable history, never silently rewrite the ledger.
                    # New evaluations use the corrected classifier.
                    legacy_power_alias_bug = (
                        stored_selection
                        == {
                            "status": "INCOMPLETE",
                            "reason": "Missing comparable post-route metric: power_mw",
                            "candidate_values": {},
                            "improvements_pct": {},
                            "settings_sha256": None,
                        }
                        and expected_selection["status"] in {"NO_GAIN", "TRADEOFF", "IMPROVEMENT"}
                        and persisted.ppa_comparison is not None
                        and "estimated_power_mw" in persisted.ppa_comparison.metrics
                        and "power_mw" not in persisted.ppa_comparison.metrics
                    )
                    if (
                        entry.get("candidate_id") != persisted.candidate_id
                        or evaluation_id != persisted.evaluation_id
                        or entry.get("candidate_sha256")
                        != persisted.request.candidate.rtl_files[0].sha256
                        or entry.get("evaluation_status") != persisted.overall_status
                        or (stored_selection != expected_selection and not legacy_power_alias_bug)
                    ):
                        raise CoordinatorError(
                            "Physical selection ledger differs from its evaluation"
                        )
                    self._physical_attachments[evaluation_id] = entry
                    self._physical_entries.append(entry)
                elif entry.get("event") == "REFLECTED" and experiment_sha256 is not None:
                    self._check_reflection_event(entry)
                elif (
                    entry.get("event") in {"DECISION", "INTERRUPTED"}
                    and experiment_sha256 is not None
                ):
                    continue
                elif entry.get("event") == "INFERENCE_FAILED":
                    failure_path, failure = self._load_inference_failure(entry.get("attempt_id"))
                    if (
                        sha256_file(failure_path) != entry.get("evidence_sha256")
                        or failure.get("error_code") != entry.get("error_code")
                        or failure.get("stage") != entry.get("stage")
                    ):
                        raise CoordinatorError("Inference failure evidence mismatches ledger")
                else:
                    raise CoordinatorError("Unrecognized campaign ledger event")
        self.best_candidate_id = None
        self.best_metrics = None
        self.physical_pareto_front: list[dict[str, Any]] = []
        self._refresh_physical_front()

    def _load_inference_failure(self, attempt_id: str) -> tuple[Path, dict[str, Any]]:
        """Validate isolated failure evidence before recording or resuming it."""
        if (
            not isinstance(attempt_id, str)
            or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", attempt_id) is None
        ):
            raise CoordinatorError("Invalid failed inference attempt ID")
        root = self.output_dir / attempt_id
        path = root / "inference_failure.json"
        if (
            root.is_symlink()
            or root.resolve().parent != self.output_dir
            or path.is_symlink()
            or not path.is_file()
        ):
            raise CoordinatorError("Missing or unsafe Designer inference failure evidence")
        try:
            failure = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CoordinatorError("Invalid inference failure evidence") from exc
        if (
            not isinstance(failure, dict)
            or failure.get("status") != "INFERENCE_FAILED"
            or failure.get("candidate_id") != attempt_id
            or not all(
                isinstance(failure.get(k), str) and failure[k] for k in ("error_code", "stage")
            )
        ):
            raise CoordinatorError("Designer inference evidence mismatch")
        return path, failure

    @property
    def attempts_started(self) -> int:
        return self._iterations_run

    @staticmethod
    def read_outcome(entry: dict[str, Any]) -> IterationOutcome:
        """Read a completed attempt using the integrity references in the ledger."""
        refs = entry["artifacts"]
        parsed = {}
        schemas = {
            "proposal": CandidateProposal,
            "evaluation": EvaluationResult,
            "learning": LearningRecord,
        }
        for name, raw in refs.items():
            ref = ArtifactRef.model_validate(raw)
            path = Path(ref.path)
            if path.is_symlink() or sha256_file(path) != ref.sha256:
                raise CoordinatorError(f"Changed {name} evidence: {path}")
            if name in schemas:
                parsed[name] = schemas[name].model_validate_json(path.read_bytes())
        return IterationOutcome(
            parsed["proposal"],
            parsed.get("evaluation"),
            parsed.get("learning"),
            entry["disposition"],
            entry.get("reason"),
        )

    def record_interrupted_attempt(self) -> None:
        if self.events and self.events[-1]["event"] == "STARTED":
            self._append_event(
                {
                    "event": "INTERRUPTED",
                    "attempt_id": self.events[-1]["attempt_id"],
                    "reason": "Previously started attempt consumed its slot without a completed receipt",
                }
            )

    def _check_reflection_event(self, entry: dict[str, Any]) -> None:
        candidate_id = entry.get("candidate_id")
        if not isinstance(candidate_id, str) or not re.fullmatch(r"[0-9a-f]{12}", candidate_id):
            raise CoordinatorError("Invalid reflection candidate identity")
        ref = ArtifactRef.model_validate(entry["reflection"])
        path = Path(ref.path)
        if (
            path.is_symlink()
            or path.parent.is_symlink()
            or path.resolve().parent != self.output_dir / candidate_id / "reflections"
            or not path.is_file()
            or artifact_ref(path) != ref
        ):
            raise CoordinatorError("Reflection receipt evidence changed")
        receipt = json.loads(path.read_text(encoding="utf-8"))
        if receipt.get("status") != "REFLECTION_ACCEPTED" or receipt.get(
            "feedback_sha256"
        ) != entry.get("feedback_sha256"):
            raise CoordinatorError("Reflection feedback hash differs from receipt")

    def record_reflection(self, candidate_id: str, path: Path, feedback: str) -> None:
        entry = {
            "event": "REFLECTED",
            "candidate_id": candidate_id,
            "reflection": artifact_ref(path).model_dump(mode="json"),
            "feedback_sha256": hashlib.sha256(feedback.encode("utf-8")).hexdigest(),
        }
        self._check_reflection_event(entry)
        existing = [
            item
            for item in self.events
            if item["event"] == "REFLECTED" and item.get("candidate_id") == candidate_id
        ]
        if existing:
            if len(existing) != 1 or any(existing[0].get(k) != v for k, v in entry.items()):
                raise CoordinatorError("Saved reflection differs from ledger")
            return
        self._append_event(entry)

    def record_decision(self, *, reason: str, candidates: tuple[str, ...]) -> None:
        self._append_event({"event": "DECISION", "reason": reason, "candidates": candidates})

    def _append_event(self, entry: dict[str, Any]) -> None:
        """Append one audit entry without altering any prev campaign record."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        ledger = self.output_dir / f"{self.campaign_id}.jsonl"
        entry = {
            "schema_version": "rtlrecipe.event.v1",
            "campaign_id": self.campaign_id,
            "campaign_signature": self._campaign_signature,
            "iteration": self._iterations_run,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            **entry,
        }
        CampaignEvent.model_validate(entry)
        with ledger.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
        self.events.append(entry)

    def _record(self, outcome: IterationOutcome) -> None:
        """Record a completed attempt; started already consumed its budget."""
        artifacts = {}
        if self._experiment_sha256 is not None:
            attempt = self.output_dir / outcome.proposal.candidate_id
            paths = {"proposal": attempt / "proposal.json", "candidate": attempt / "candidate.v"}
            if outcome.evaluation is not None:
                evaluation_id = outcome.evaluation.evaluation_id
                evaluation = attempt / "evaluations" / evaluation_id / "evaluation.json"
                if evaluation.is_file():
                    paths["evaluation"] = evaluation
                if outcome.learning is not None:
                    learning = attempt / "learning" / evaluation_id
                    paths.update(
                        learning=learning / "learning.json", summary=learning / "summary.md"
                    )
            for name in (
                "compile.log",
                "model_response.txt",
                "repair_response.txt",
                "inference_calls.json",
                "run_metadata.json",
            ):
                if (attempt / name).is_file():
                    paths[name] = attempt / name
            artifacts = {
                "artifacts": {
                    name: artifact_ref(path).model_dump(mode="json") for name, path in paths.items()
                }
            }
        self._append_event(
            {
                **artifacts,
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

    def _refresh_physical_front(self) -> None:
        """Only a comparable, non-regressing routed improvement can rank."""
        self.physical_pareto_front = pareto_front(self._physical_entries)
        if len(self.physical_pareto_front) == 1:
            winner = self.physical_pareto_front[0]
            self.best_candidate_id = winner["candidate_id"]
            self.best_metrics = dict(winner["selection"]["candidate_values"])
        else:
            # No improved candidates, or several nondominated alternatives:
            # never invent a single winner.
            self.best_candidate_id = None
            self.best_metrics = None

    def attach_completed_evaluation(self, evaluation_path: str | Path) -> PhysicalAttachment:
        """Link a persisted replay to the Coordinator and Learner without rerunning EDA.

        Validate its frozen request, oracle, source hashes and report location.
        Append exactly one attachment event. Never count imports as Designer iterations.
        """
        supplied = Path(evaluation_path)
        if supplied.is_symlink():
            raise CoordinatorError("Evaluation report symlinks are forbidden")
        try:
            report = supplied.resolve(strict=True)
            result = EvaluationResult.model_validate_json(report.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CoordinatorError(f"Cannot read typed evaluation: {exc}") from exc
        root = (self.output_dir / result.candidate_id).resolve()
        expected = root / "evaluations" / result.evaluation_id / "evaluation.json"
        if root.parent != self.output_dir or report != expected:
            raise CoordinatorError("Evaluation file is outside its expected campaign attempt")
        proposal_path = root / "proposal.json"
        if proposal_path.is_symlink():
            raise CoordinatorError("Proposal symlinks are forbidden")
        # A full request rebuild independently checks proposal hash, candidate RTL,
        # golden RTL, baseline, specification and exact frozen paths.
        expected_request, checked_root = build_evaluation_request(
            proposal_path,
            context=self.context,
            policy=self.policy,
            campaign_id=self.campaign_id,
            evaluation_id=result.evaluation_id,
        )
        if checked_root != root or result.request != expected_request:
            raise CoordinatorError("Physical replay request changed since evaluation")
        if (
            not self.policy.require_physical_ppa_for_eligibility
            or "physical_ppa" not in result.stages
        ):
            raise CoordinatorError("Attachment requires an evaluated physical-PPA policy")
        oracle_path = root / "evaluations" / result.evaluation_id / "evidence" / "oracle.json"
        try:
            oracle = json.loads(oracle_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CoordinatorError(f"Missing evaluation oracle: {exc}") from exc
        if oracle != {
            "testbench_top": self.testbench_top,
            "success_marker": self.success_marker,
            "testbench_hashes": [ref.sha256 for ref in self.context.testbenches],
        }:
            raise CoordinatorError("Physical replay oracle differs from campaign settings")
        refs = [*result.evidence]
        for stage in result.stages.values():
            refs.extend(stage.artifacts)
            if stage.log is not None:
                refs.append(stage.log)
        if result.formal_equivalence.log is not None:
            refs.append(result.formal_equivalence.log)
        for metric in result.metrics.values():
            if metric.evidence is not None:
                refs.append(metric.evidence)
        if result.ppa_comparison:
            for comparison in result.ppa_comparison.metrics.values():
                for metric in (comparison.baseline, comparison.candidate):
                    if metric.evidence is not None:
                        refs.append(metric.evidence)
        # Recheck every existing referenced artifact hash. A copied JSON alone
        # must never be treated as verified physical evidence.
        checked: set[str] = set()
        for ref in refs:
            if ref.path in checked:
                continue
            target = Path(ref.path)
            if target.is_symlink() or not target.is_file() or sha256_file(target) != ref.sha256:
                raise CoordinatorError(f"Evaluation evidence changed or is missing: {ref.path}")
            checked.add(ref.path)
        if str(oracle_path) not in checked:
            raise CoordinatorError("Oracle hash not bound to immutable evaluation evidence")
        report_hash = sha256_file(report)
        attached = self._physical_attachments.get(result.evaluation_id)
        if attached is not None:
            if attached["evaluation"]["sha256"] != report_hash:
                raise CoordinatorError("Existing evaluation attachment conflicts with this report")
            record = LearningRecord.model_validate_json(
                Path(attached["learning"]["path"]).read_text(encoding="utf-8")
            )
            return PhysicalAttachment(
                result,
                record,
                attached["selection"]["status"],
                tuple(item["candidate_id"] for item in self.physical_pareto_front),
                already_attached=True,
            )

        record_path = root / "learning" / result.evaluation_id / "learning.json"
        if record_path.exists():
            record = LearningRecord.model_validate_json(record_path.read_text(encoding="utf-8"))
        else:
            record, record_path = LearningEngine().learn(
                proposal_path=proposal_path,
                evaluation_path=report,
                candidate_root=root,
            )
        expected_changes = {
            name: metric.absolute_change
            for name, metric in (
                result.ppa_comparison.metrics.items() if result.ppa_comparison else ()
            )
            if metric.status == "COMPARABLE" and metric.absolute_change is not None
        }
        if (
            record.evaluation_id != result.evaluation_id
            or record.campaign_id != result.campaign_id
            or record.candidate_id != result.candidate_id
            or record.evaluation.sha256 != report_hash
            or record.proposal.sha256 != sha256_file(proposal_path)
            or Path(record.evaluation.path).resolve() != report
            or Path(record.proposal.path).resolve() != proposal_path
            or record.formal_status != result.formal_equivalence.status
            or record.evaluation_status != result.overall_status
            or record.stage_statuses
            != {name: stage.status for name, stage in result.stages.items()}
            or record.comparable_ppa_changes != expected_changes
        ):
            raise CoordinatorError("Learning record does not match immutable evaluation")
        selection = classify_physical_evaluation(result)
        event = {
            "event": "PHYSICAL_EVALUATION_ATTACHED",
            "candidate_id": result.candidate_id,
            "candidate_sha256": result.request.candidate.rtl_files[0].sha256,
            "evaluation_id": result.evaluation_id,
            "evaluation_status": result.overall_status,
            "selection": selection.as_dict(),
            "evaluation": {"path": str(report), "sha256": report_hash},
            "learning": {"path": str(record_path), "sha256": sha256_file(record_path)},
            "proposal": {"path": str(proposal_path), "sha256": sha256_file(proposal_path)},
        }
        self._append_event(event)
        self._physical_attachments[result.evaluation_id] = event
        self._physical_entries.append(event)
        self._refresh_physical_front()
        return PhysicalAttachment(
            result,
            record,
            selection.status,
            tuple(item["candidate_id"] for item in self.physical_pareto_front),
        )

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
        feedback_digest = (
            hashlib.sha256(feedback.encode("utf-8")).hexdigest() if feedback is not None else None
        )
        reservation = {"attempt_id": uuid4().hex[:12]} if self._experiment_sha256 else {}
        # Record the exact feedback fingerprint before inference. Never store
        # source RTL, prompts, secrets, or feedback text in the campaign ledger.
        self._append_event(
            {
                "event": "STARTED",
                **reservation,
                "learner_feedback_sha256": feedback_digest,
                "feedback_mode": getattr(self, "_research_feedback_mode", None),
            }
        )
        if len(self.context.golden_rtl_files) != 1 or self.context.specification is None:
            raise CoordinatorError("Designer requires a single RTL file and a specification")
        generated = await designer.generate_verilog(
            rtl_path=self.context.golden_rtl_files[0].path,
            spec_path=self.context.specification.path,
            report_path=self.context.baseline_report.path,
            output_dir=str(self.output_dir),
            learner_feedback=feedback,
            **reservation,
        )
        if reservation and generated.get("candidate_id") != reservation["attempt_id"]:
            raise CoordinatorError("Designer response differs from reserved attempt ID")
        if isinstance(generated, dict) and generated.get("status") == "INFERENCE_FAILED":
            path, failure = self._load_inference_failure(generated.get("candidate_id"))
            if any(failure[k] != generated.get(k) for k in ("error_code", "stage")):
                raise CoordinatorError("Designer inference evidence mismatch")
            self._append_event(
                {
                    "event": "INFERENCE_FAILED",
                    "attempt_id": failure["candidate_id"],
                    "error_code": failure["error_code"],
                    "stage": failure["stage"],
                    "evidence_sha256": sha256_file(path),
                }
            )
            return IterationOutcome(None, None, None, "INFERENCE_FAILED", failure["error_code"])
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
        # The Designer must disclose the actual feedback hash it received.
        # Catch stale/missing guidance before any independent EDA gates execute.
        if proposal.learning_feedback_sha256 != feedback_digest:
            raise CoordinatorError(
                "Designer proposal does not bind the supplied Learner feedback SHA-256"
            )
        if proposal.status not in EVALUATABLE_STATUSES:
            outcome = IterationOutcome(proposal, None, None, "SKIPPED", proposal.status)
            self._record(outcome)
            return outcome
        if self.novelty_guard:
            candidate_path = proposal_path.parent / "candidate.v"
            golden_path = Path(self.context.golden_rtl_files[0].path)
            if candidate_path.is_symlink():
                raise CoordinatorError("Candidate symlinks are forbidden")
            if cosmetic_fingerprint(candidate_path.read_text()) == cosmetic_fingerprint(
                golden_path.read_text()
            ):
                outcome = IterationOutcome(
                    proposal, None, None, "REPEATED", "LIKELY_COSMETIC_DUPLICATE_OF:GOLDEN"
                )
                self._record(outcome)
                return outcome
            prior = find_cosmetic_duplicate(
                proposal_path.parent / "candidate.v",
                output_dir=self.output_dir,
                top_module=self.context.top_module,
            )
            if prior is not None:
                outcome = IterationOutcome(
                    proposal,
                    None,
                    None,
                    "REPEATED",
                    f"LIKELY_COSMETIC_DUPLICATE_OF:{prior}",
                )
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
        cells = evaluation.generic_cell_count
        expected_cell_change = (
            cells.absolute_change if cells is not None and cells.status == "COMPARABLE" else None
        )
        if (
            learning.generic_cell_count_change != expected_cell_change
            or learning.evaluation_status != evaluation.overall_status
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
        self,
        *,
        designer: Any,
        evaluator: Any,
        learner: Any,
        initial_feedback: str | None = None,
        post_evaluation: Callable[[IterationOutcome], Awaitable[str]] | None = None,
        feedback_mode: str = "auto",
        feedback_transform: Callable[[IterationOutcome, str, bool], Awaitable[str]] | None = None,
        stop_when: Callable[[IterationOutcome], bool] | None = None,
        resume: bool = False,
        stop_after_feedback: Callable[[], bool] | None = None,
        fixed_budget: bool = False,
    ) -> list[IterationOutcome]:
        """Bounded run with explicit evidence visibility for DAC ablations.

        A physical callback is executed for *scoring* even when its response is
        blinded from the next Designer in the none/local arms. Existing callers
        retain the auto behavior. A local-only run cannot claim physical feedback.
        """
        if feedback_mode not in {"auto", "none", "local", "local_seeded", "physical"}:
            raise CoordinatorError("Unknown feedback mode")
        mode = (
            ("physical" if post_evaluation is not None else "local")
            if feedback_mode == "auto"
            else feedback_mode
        )
        if mode in {"none", "local"} and initial_feedback is not None and not resume:
            raise CoordinatorError("A blinded arm cannot start with prior feedback")
        if mode == "local_seeded" and not initial_feedback:
            raise CoordinatorError(
                "A seeded local campaign requires hash-verified initial feedback"
            )
        if mode == "physical" and post_evaluation is None:
            raise CoordinatorError("Physical feedback requires independent routed scoring")
        # Mark each STARTED event with the feedback visibility contract.
        self._research_feedback_mode = mode
        outcomes: list[IterationOutcome] = []
        feedback: str | None = None if mode == "none" else initial_feedback
        while self._iterations_run < self.max_iterations:
            outcome = await self.run_one(
                designer=designer, evaluator=evaluator, learner=learner, feedback=feedback
            )
            outcomes.append(outcome)
            if stop_when is not None and stop_when(outcome):
                break
            if outcome.disposition == "INFERENCE_FAILED":
                if self.continue_after_inference_failure:
                    continue
                break
            if fixed_budget and outcome.disposition in {"SKIPPED", "REPEATED"}:
                if outcome.proposal is None:
                    raise CoordinatorError("Unscored attempt lacks its proposal")
                expected = unscored_attempt_feedback(
                    outcome.proposal, outcome.disposition, outcome.reason
                )
                if mode == "none":
                    feedback = None
                else:
                    feedback = await learner.learn_from_unscored_attempt(
                        outcome.proposal.model_dump(mode="json"),
                        outcome.disposition,
                        outcome.reason,
                    )
                    if feedback != expected:
                        raise CoordinatorError("Unscored feedback differs from proposal evidence")
                    if feedback_transform is not None:
                        feedback = await feedback_transform(outcome, feedback, False)
                        if not isinstance(feedback, str) or not 0 < len(feedback) <= 2048:
                            raise CoordinatorError("Invalid unscored LLM feedback")
                # The attempt is already reserved and recorded; do not execute EDA.
                continue
            if outcome.disposition == "REPEATED" and getattr(self, "novelty_guard", False):
                # A repeated design consumes an attempt but never burns EDA/PPA.
                # Keep the deterministic feedback context and ask for a genuinely
                # different structure, unless feedback is experimentally blinded.
                if mode != "none":
                    previous = feedback or ""
                    feedback = (
                        previous[:1470] + "\nNOVELTY: This candidate was a cosmetic repeat; change "
                        "the synthesized hardware structure, not Verilog formatting."
                    )[:2048]
                continue
            if outcome.disposition != "EVALUATED" or outcome.learning is None:
                if fixed_budget:
                    raise CoordinatorError("Unexpected outcome or missing evaluation lesson")
                break
            evaluation = outcome.evaluation
            local_verified = (
                evaluation is not None
                and evaluation.overall_status in {"VERIFIED", "ELIGIBLE"}
                and evaluation.formal_equivalence.status == "PROVED"
                and all(
                    evaluation.stages.get(name) is not None
                    and evaluation.stages[name].status == "PASS"
                    for name in (
                        "compilation",
                        "functional_simulation",
                        "generic_synthesis",
                    )
                )
            )

            if post_evaluation is not None and not local_verified:
                # Local Learner diagnostics are allowed for recovery but physical
                # PPA must never run on a candidate that failed any local gate.
                feedback = None if mode == "none" else outcome.learning.feedback_for_designer
                if feedback_transform is not None and feedback is not None:
                    # Summarize every finished evaluation, including the last
                    # iteration, so its lesson can seed a *future* campaign.
                    feedback = await feedback_transform(outcome, feedback, False)
                    if not isinstance(feedback, str) or not 0 < len(feedback) <= 2048:
                        raise CoordinatorError("Feedback transform returned invalid local feedback")
                continue

            routed_feedback: str | None = None
            if post_evaluation is not None:
                # All experimental arms are scored with the same physical flow;
                # only the physical arm may see its feedback before next inference.
                routed_feedback = await post_evaluation(outcome)
                if not isinstance(routed_feedback, str) or not routed_feedback.strip():
                    raise CoordinatorError(
                        "Physical callback returned no verified Learner feedback"
                    )
            if mode == "none":
                feedback = None
            elif mode in {"local", "local_seeded"}:
                feedback = outcome.learning.feedback_for_designer
            else:
                feedback = routed_feedback
            if feedback_transform is not None and feedback is not None:
                # Reflect on this result even when the campaign ends here.
                feedback = await feedback_transform(
                    outcome, feedback, post_evaluation is not None and mode == "physical"
                )
                if not isinstance(feedback, str) or not 0 < len(feedback) <= 2048:
                    raise CoordinatorError("Feedback transform returned invalid feedback")
            if stop_after_feedback is not None and stop_after_feedback():
                break
        return outcomes
