"""Three-agent integration contracts tested."""

import asyncio
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from agents.candidate_handoff import CandidateHandoffError, build_evaluation_request
from agents.context import load_design_context
from agents.coordinator import CoordinatorError, RTLOptCoordinator
from agents.learning_engine import LearningEngine, LearningEvidenceError
from agents.schemas import (
    CandidateProposal,
    EvaluationPolicy,
    EvaluationRequest,
    EvaluationResult,
    FormalResult,
    StageResult,
)


def _sha_text(path: Path) -> str:
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.design = self.root / "benchmarks" / "counter_12"
        self.design.mkdir(parents=True)
        self.manifest = self.design / "design.toml"
        self.manifest.write_text(
            '[design]\nid = "counter_12"\nsource = "RTLLM"\n'
            'source_kind = "open_source"\ntop_module = "counter_12"\n'
            '[files]\nrtl = ["golden.v"]\ntestbenches = ["tb.v"]\n'
            'specification = "spec.txt"\n',
            encoding="utf-8",
        )
        self.golden = self.design / "golden.v"
        self.golden.write_text("module counter_12; endmodule\n", encoding="utf-8")
        self.spec = self.design / "spec.txt"
        self.spec.write_text("Implement the counter.\n", encoding="utf-8")
        (self.design / "tb.v").write_text("module tb; endmodule\n", encoding="utf-8")
        self.baseline = self.root / "baseline.json"
        self.baseline.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "created_at_utc": "2026-11-10T00:00:00+00:00",
                    "overall_status": "PASS",
                    "design": {"id": "counter_12", "top_module": "counter_12"},
                    **{
                        key: {}
                        for key in (
                            "compilation",
                            "functional_validation",
                            "generic_synthesis",
                            "technology_mapping",
                            "formal_equivalence",
                            "physical_ppa",
                            "power",
                            "energy",
                            "reproducibility",
                        )
                    },
                }
            ),
            encoding="utf-8",
        )
        self.context = load_design_context(self.manifest, self.baseline)
        self.policy = EvaluationPolicy()
        self.output = self.root / "experiments"

    def make_proposal(self, *, cid: str = "abc123def456", **updates) -> Path:
        candidate_dir = self.output / cid
        candidate_dir.mkdir(parents=True, exist_ok=True)
        rtl_file = candidate_dir / "candidate.v"
        rtl_file.write_text("module counter_12; wire next_state; endmodule\n", encoding="utf-8")
        fields = {
            "candidate_id": cid,
            "model": "mock-qwen",
            "reference_module": "counter_12",
            "reference_rtl": str(self.golden),
            "spec_path": str(self.spec),
            "baseline_report": str(self.baseline),
            "rtl_path": str(rtl_file),
            "hypothesis": "Simplify a counter implementation",
            "parent_sha256": _sha_text(self.golden),
            "spec_sha256": _sha_text(self.spec),
            "baseline_report_sha256": _sha_text(self.baseline),
            "candidate_sha256": hashlib.sha256(rtl_file.read_bytes()).hexdigest(),
            "finish_reason": "stop",
            "repair_count": 0,
            "preflight_status": "PASS",
            "preflight_error": None,
            "validation_errors": [],
            "status": "GENERATED_PREFLIGHT_PASSED",
        }
        fields.update(updates)
        proposal_file = candidate_dir / "proposal.json"
        proposal_file.write_text(
            CandidateProposal(**fields).model_dump_json(indent=2), encoding="utf-8"
        )
        return proposal_file

    def make_request(self, proposal_file: Path) -> EvaluationRequest:
        req, root = build_evaluation_request(
            proposal_file,
            context=self.context,
            policy=self.policy,
            campaign_id="test-campaign",
            evaluation_id="eval-001",
        )
        self.assertEqual(root, proposal_file.parent)
        return req


class HandoffTests(Fixture):
    def test_valid_handoff_binds_frozen_context_and_real_hashes(self) -> None:
        proposal = self.make_proposal()
        request = self.make_request(proposal)
        self.assertEqual(request.candidate.source_format, "designer_proposal")
        self.assertEqual(request.candidate.proposal.path, str(proposal))
        self.assertEqual(request.candidate.rtl_files[0].path, str(proposal.parent / "candidate.v"))
        self.assertEqual(request.design_context, self.context)
        self.assertEqual(request.policy, self.policy)

    def test_reject_non_evaluable_proposals(self) -> None:
        for status in ("GENERATION_REJECTED", "NO_CHANGE_PROPOSED"):
            with self.subTest(status=status):
                proposal = self.make_proposal(status=status)
                with self.assertRaisesRegex(CandidateHandoffError, "not evaluatable"):
                    self.make_request(proposal)

    def test_detects_modified_candidate(self) -> None:
        proposal = self.make_proposal()
        (proposal.parent / "candidate.v").write_text("module edited; endmodule", encoding="utf-8")
        with self.assertRaisesRegex(CandidateHandoffError, "candidate SHA-256"):
            self.make_request(proposal)

    def test_detects_tampered_golden_even_if_proposal_hash_is_updated(self) -> None:
        proposal = self.make_proposal()
        self.golden.write_text("module hacked; endmodule\n", encoding="utf-8")
        changed = CandidateProposal.model_validate_json(proposal.read_text()).model_copy(
            update={"parent_sha256": _sha_text(self.golden)}
        )
        proposal.write_text(changed.model_dump_json(), encoding="utf-8")
        with self.assertRaisesRegex(CandidateHandoffError, "differs from frozen reference"):
            self.make_request(proposal)

    def test_detects_wrong_module_and_reference_paths(self) -> None:
        proposal = self.make_proposal(reference_module="wrong_module")
        with self.assertRaisesRegex(CandidateHandoffError, "top module"):
            self.make_request(proposal)
        proposal = self.make_proposal(reference_rtl=str(self.spec))
        with self.assertRaisesRegex(CandidateHandoffError, "golden RTL"):
            self.make_request(proposal)

    def test_rejects_candidate_escaping_root(self) -> None:
        outside = self.root / "outside.v"
        outside.write_text("module counter_12; endmodule\n", encoding="utf-8")
        proposal = self.make_proposal(
            rtl_path=str(outside), candidate_sha256=hashlib.sha256(outside.read_bytes()).hexdigest()
        )
        with self.assertRaisesRegex(CandidateHandoffError, "escapes"):
            self.make_request(proposal)

    def test_rejects_wrong_directory_and_failed_preflight(self) -> None:
        proposal = self.make_proposal()
        proposal.rename(proposal.parent / "not_proposal.json")
        with self.assertRaisesRegex(CandidateHandoffError, "proposal.json"):
            self.make_request(proposal.parent / "not_proposal.json")
        proposal = self.make_proposal(preflight_status="FAIL", status="GENERATED_NOT_VERIFIED")
        with self.assertRaisesRegex(CandidateHandoffError, "preflight"):
            self.make_request(proposal)


class FakeDesigner:
    def __init__(self, fixture: Fixture, *, status: str = "GENERATED_PREFLIGHT_PASSED"):
        self.fixture = fixture
        self.status = status
        self.feedback: list[str | None] = []

    async def generate_verilog(self, **kwargs):
        self.feedback.append(kwargs["learner_feedback"])
        cid = f"{len(self.feedback):012x}"
        proposal = self.fixture.make_proposal(cid=cid, status=self.status)
        candidate = proposal.parent / "candidate.v"
        candidate.write_text(
            f"module counter_12; wire state_{len(self.feedback)}; endmodule\n", encoding="utf-8"
        )
        fields = CandidateProposal.model_validate_json(proposal.read_text()).model_copy(
            update={
                "candidate_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
                "learning_feedback_sha256": (
                    hashlib.sha256(kwargs["learner_feedback"].encode()).hexdigest()
                    if kwargs["learner_feedback"]
                    else None
                ),
            }
        )
        proposal.write_text(fields.model_dump_json(), encoding="utf-8")
        return fields.model_dump(mode="json")


class FakeEvaluator:
    def __init__(self, *, formal_status: str = "PROVED", compilation_status: str = "PASS"):
        self.formal_status = formal_status
        self.compilation_status = compilation_status
        self.calls = 0

    async def evaluate_candidate(self, **kwargs):
        self.calls += 1
        request = EvaluationRequest.model_validate(kwargs["request"])
        root = Path(kwargs["candidate_root"])
        status = (
            "INCOMPLETE"
            if self.compilation_status != "PASS"
            else "VERIFIED"
            if self.formal_status == "PROVED"
            else "UNVERIFIED"
        )
        result = EvaluationResult(
            request=request,
            evaluation_id=request.evaluation_id,
            campaign_id=request.campaign_id,
            attempt_id=request.attempt_id,
            candidate_id=request.candidate.candidate_id,
            design_id=request.design_context.design_id,
            created_at_utc="2026-11-10T00:00:00+00:00",
            overall_status=status,
            stages={
                "compilation": StageResult(status=self.compilation_status),
                "functional_simulation": StageResult(status="PASS"),
                "formal_equivalence": StageResult(
                    status="PASS" if self.formal_status == "PROVED" else "INCONCLUSIVE"
                ),
            },
            formal_equivalence=FormalResult(status=self.formal_status),
        )
        report = root / "evaluations" / request.evaluation_id / "evaluation.json"
        report.parent.mkdir(parents=True, exist_ok=False)
        report.write_text(result.model_dump_json(), encoding="utf-8")
        return {"evaluation": result.model_dump(mode="json"), "report_path": str(report)}


class FakeLearner:
    def __init__(self):
        self.calls = 0

    async def learn_from_evaluation(self, **kwargs):
        self.calls += 1
        record, path = LearningEngine().learn(**kwargs)
        return {"learning": record.model_dump(mode="json"), "record_path": str(path)}


class RepeatingDesigner(FakeDesigner):
    async def generate_verilog(self, **kwargs):
        result = await super().generate_verilog(**kwargs)
        candidate_file = Path(result["rtl_path"])
        candidate_file.write_text("module counter_12; wire same; endmodule\n", encoding="utf-8")
        result["candidate_sha256"] = hashlib.sha256(candidate_file.read_bytes()).hexdigest()
        (candidate_file.parent / "proposal.json").write_text(
            CandidateProposal.model_validate(result).model_dump_json(), encoding="utf-8"
        )
        return result


class MisreportingLearner(FakeLearner):
    async def learn_from_evaluation(self, **kwargs):
        response = await super().learn_from_evaluation(**kwargs)
        response["learning"]["evaluation_status"] = "ELIGIBLE"
        return response


class AgentLoopTests(Fixture):
    def coordinator(self, *, max_iterations: int = 2) -> RTLOptCoordinator:
        return RTLOptCoordinator(
            campaign_id="test-campaign",
            context=self.context,
            policy=self.policy,
            output_dir=self.output,
            testbench_top="tb",
            success_marker="Passed!",
            max_iterations=max_iterations,
        )

    def test_bounded_feedback_flows_from_evaluator_through_learner_to_designer(self):
        designer, evaluator, learner = FakeDesigner(self), FakeEvaluator(), FakeLearner()
        coordinator = self.coordinator()
        outcomes = asyncio.run(
            coordinator.run_campaign(designer=designer, evaluator=evaluator, learner=learner)
        )
        self.assertEqual(len(outcomes), 2)
        self.assertEqual((evaluator.calls, learner.calls), (2, 2))
        self.assertIsNone(designer.feedback[0])
        self.assertIn("Prior attempt", designer.feedback[1])
        self.assertEqual(outcomes[0].learning.next_action, "MEASURE_PPA")
        self.assertEqual(outcomes[0].evaluation.overall_status, "VERIFIED")
        self.assertEqual(
            outcomes[1].proposal.learning_feedback_sha256,
            hashlib.sha256(designer.feedback[1].encode()).hexdigest(),
        )
        self.assertTrue(
            (
                self.output / "000000000001" / "learning" / "000000000001-eval" / "summary.md"
            ).is_file()
        )
        ledger = (self.output / "test-campaign.jsonl").read_text().splitlines()
        self.assertEqual(len(ledger), 4)
        self.assertEqual(json.loads(ledger[0])["event"], "STARTED")
        self.assertEqual(json.loads(ledger[1])["evaluation_status"], "VERIFIED")
        with self.assertRaisesRegex(CoordinatorError, "budget exhausted"):
            asyncio.run(
                coordinator.run_one(designer=designer, evaluator=evaluator, learner=learner)
            )

        # Restarts recover attempt count and cannot reset the campaign's budget.
        resumed = self.coordinator()
        with self.assertRaisesRegex(CoordinatorError, "budget exhausted"):
            asyncio.run(resumed.run_one(designer=designer, evaluator=evaluator, learner=learner))

    def test_campaign_cannot_reuse_id_with_modified_oracle(self):
        designer, evaluator, learner = FakeDesigner(self), FakeEvaluator(), FakeLearner()
        asyncio.run(
            self.coordinator(max_iterations=1).run_one(
                designer=designer, evaluator=evaluator, learner=learner
            )
        )
        with self.assertRaisesRegex(CoordinatorError, "settings differ"):
            RTLOptCoordinator(
                campaign_id="test-campaign",
                context=self.context,
                policy=self.policy,
                output_dir=self.output,
                testbench_top="tb",
                success_marker="Different marker",
                max_iterations=2,
            )

    def test_crashed_attempt_consumes_budget_after_restart(self):
        class CrashingDesigner:
            async def generate_verilog(self, **kwargs):
                raise RuntimeError("model unavailable")

        coordinator = self.coordinator(max_iterations=1)
        with self.assertRaisesRegex(RuntimeError, "model unavailable"):
            asyncio.run(
                coordinator.run_one(
                    designer=CrashingDesigner(), evaluator=FakeEvaluator(), learner=FakeLearner()
                )
            )
        resumed = self.coordinator(max_iterations=1)
        with self.assertRaisesRegex(CoordinatorError, "budget exhausted"):
            asyncio.run(
                resumed.run_one(
                    designer=FakeDesigner(self), evaluator=FakeEvaluator(), learner=FakeLearner()
                )
            )

    def test_rejects_unsafe_campaign_names_and_output_roots(self):
        with self.assertRaisesRegex(ValueError, "Campaign ID"):
            RTLOptCoordinator(
                campaign_id="../outside",
                context=self.context,
                policy=self.policy,
                output_dir=self.output,
                testbench_top="tb",
                success_marker="Passed!",
            )
        with self.assertRaisesRegex(ValueError, "overlap"):
            RTLOptCoordinator(
                campaign_id="okay",
                context=self.context,
                policy=self.policy,
                output_dir=self.root,
                testbench_top="tb",
                success_marker="Passed!",
            )

    def test_inconclusive_formal_cannot_be_promoted_and_is_learned(self):
        designer = FakeDesigner(self)
        evaluator = FakeEvaluator(formal_status="INCONCLUSIVE")
        learner = FakeLearner()
        outcome = asyncio.run(
            self.coordinator(max_iterations=1).run_one(
                designer=designer, evaluator=evaluator, learner=learner
            )
        )
        self.assertEqual(outcome.evaluation.overall_status, "UNVERIFIED")
        self.assertEqual(outcome.learning.formal_status, "INCONCLUSIVE")
        self.assertEqual(outcome.learning.next_action, "ESTABLISH_PROOF")

    def test_timeout_does_not_generate_false_correctness_claim(self):
        designer = FakeDesigner(self)
        evaluator = FakeEvaluator(compilation_status="TIMEOUT")
        outcome = asyncio.run(
            self.coordinator(max_iterations=1).run_one(
                designer=designer, evaluator=evaluator, learner=FakeLearner()
            )
        )
        self.assertEqual(outcome.evaluation.overall_status, "INCOMPLETE")
        self.assertEqual(outcome.learning.next_action, "INVESTIGATE_ERROR")
        self.assertIn("did not pass", outcome.learning.finding)

    def test_identical_candidate_stops_before_second_eda_run(self):
        designer, evaluator, learner = RepeatingDesigner(self), FakeEvaluator(), FakeLearner()
        outcomes = asyncio.run(
            self.coordinator().run_campaign(designer=designer, evaluator=evaluator, learner=learner)
        )
        self.assertEqual([outcome.disposition for outcome in outcomes], ["EVALUATED", "REPEATED"])
        self.assertEqual((evaluator.calls, learner.calls), (1, 1))

    def test_misreporting_learner_cannot_change_verdict(self):
        designer, evaluator, learner = FakeDesigner(self), FakeEvaluator(), MisreportingLearner()
        with self.assertRaisesRegex(CoordinatorError, "evidence-derived"):
            asyncio.run(
                self.coordinator(max_iterations=1).run_one(
                    designer=designer, evaluator=evaluator, learner=learner
                )
            )

    def test_generation_rejection_skips_evaluator_and_learner(self):
        designer = FakeDesigner(self, status="NO_CHANGE_PROPOSED")
        evaluator, learner = FakeEvaluator(), FakeLearner()
        outcomes = asyncio.run(
            self.coordinator().run_campaign(designer=designer, evaluator=evaluator, learner=learner)
        )
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0].disposition, "SKIPPED")
        self.assertEqual((evaluator.calls, learner.calls), (0, 0))

    def test_learner_rejects_modified_evaluation_proposal_link(self):
        designer, evaluator, learner = FakeDesigner(self), FakeEvaluator(), FakeLearner()
        outcome = asyncio.run(
            self.coordinator(max_iterations=1).run_one(
                designer=designer, evaluator=evaluator, learner=learner
            )
        )
        proposal = self.output / outcome.proposal.candidate_id / "proposal.json"
        report = (
            self.output
            / outcome.proposal.candidate_id
            / "evaluations"
            / outcome.evaluation.evaluation_id
            / "evaluation.json"
        )
        with self.assertRaises(FileExistsError):
            LearningEngine().learn(
                proposal_path=proposal, evaluation_path=report, candidate_root=proposal.parent
            )
        proposal.write_text(proposal.read_text() + "\n", encoding="utf-8")
        with self.assertRaisesRegex(LearningEvidenceError, "hash"):
            LearningEngine().learn(
                proposal_path=proposal, evaluation_path=report, candidate_root=proposal.parent
            )


class FailedInferenceTests(Fixture):
    def coordinator(self, *, recover=True, policy_hash="a" * 64):
        return RTLOptCoordinator(
            campaign_id="recovery-campaign",
            context=self.context,
            policy=self.policy,
            output_dir=self.output,
            testbench_top="tb",
            success_marker="Passed!",
            max_iterations=2,
            continue_after_inference_failure=recover,
            inference_policy_sha256=policy_hash,
            novelty_guard=True,
        )

    def failure_designer(self, *, then_succeed=False, response_id=None):
        fixture = self
        succeeding = FakeDesigner(self)

        class Designer:
            calls = 0

            async def generate_verilog(self, **kwargs):
                self.calls += 1
                if then_succeed and self.calls > 1:
                    return await succeeding.generate_verilog(**kwargs)
                cid = f"failed-{self.calls}"
                root = fixture.output / cid
                root.mkdir(parents=True)
                record = {
                    "status": "INFERENCE_FAILED",
                    "candidate_id": cid,
                    "error_code": "OUTPUT_BUDGET_EXHAUSTED",
                    "stage": "hypothesis",
                }
                (root / "inference_failure.json").write_text(json.dumps(record))
                return {**record, "candidate_id": response_id or cid}

        return Designer()

    def test_failures_consume_budget_without_eda_learning_or_physical_dispatch(self):
        evaluator, learner = FakeEvaluator(), FakeLearner()
        physical_calls = []

        async def physical(outcome):
            physical_calls.append(outcome)
            raise AssertionError("Failure must never dispatch PPA")

        outcomes = asyncio.run(
            self.coordinator().run_campaign(
                designer=self.failure_designer(),
                evaluator=evaluator,
                learner=learner,
                post_evaluation=physical,
                feedback_mode="physical",
            )
        )
        self.assertEqual([o.disposition for o in outcomes], ["INFERENCE_FAILED"] * 2)
        self.assertTrue(all(o.proposal is None for o in outcomes))
        self.assertEqual((evaluator.calls, learner.calls, len(physical_calls)), (0, 0, 0))
        resumed = self.coordinator()
        self.assertEqual(resumed._iterations_run, 2)
        self.assertIsNone(resumed.best_candidate_id)
        self.assertEqual(
            asyncio.run(
                resumed.run_campaign(
                    designer=self.failure_designer(),
                    evaluator=evaluator,
                    learner=learner,
                )
            ),
            [],
        )
        entries = [
            json.loads(line)
            for line in (self.output / "recovery-campaign.jsonl").read_text().splitlines()
        ]
        self.assertEqual([e["event"] for e in entries], ["STARTED", "INFERENCE_FAILED"] * 2)
        self.assertTrue(
            all(e["feedback_mode"] == "physical" for e in entries if e["event"] == "STARTED")
        )

    def test_failure_then_success_preserves_learner_flow(self):
        evaluator, learner = FakeEvaluator(), FakeLearner()
        outcomes = asyncio.run(
            self.coordinator().run_campaign(
                designer=self.failure_designer(then_succeed=True),
                evaluator=evaluator,
                learner=learner,
            )
        )
        self.assertEqual([o.disposition for o in outcomes], ["INFERENCE_FAILED", "EVALUATED"])
        self.assertEqual((evaluator.calls, learner.calls), (1, 1))
        self.assertIsNotNone(outcomes[1].learning)

    def test_stop_policy_and_changed_recovery_settings(self):
        outcomes = asyncio.run(
            self.coordinator(recover=False).run_campaign(
                designer=self.failure_designer(),
                evaluator=FakeEvaluator(),
                learner=FakeLearner(),
            )
        )
        self.assertEqual(len(outcomes), 1)
        with self.assertRaisesRegex(CoordinatorError, "settings differ"):
            self.coordinator(recover=True)
        with self.assertRaisesRegex(CoordinatorError, "settings differ"):
            self.coordinator(recover=False, policy_hash="b" * 64)

    def test_resume_rejects_modified_failure_evidence(self):
        asyncio.run(
            self.coordinator().run_one(
                designer=self.failure_designer(),
                evaluator=FakeEvaluator(),
                learner=FakeLearner(),
            )
        )
        (self.output / "failed-1" / "inference_failure.json").write_text("{}")
        with self.assertRaises(CoordinatorError):
            self.coordinator()

    def test_failure_response_cannot_escape_campaign(self):
        with self.assertRaisesRegex(CoordinatorError, "attempt ID"):
            asyncio.run(
                self.coordinator().run_one(
                    designer=self.failure_designer(response_id="../outside"),
                    evaluator=FakeEvaluator(),
                    learner=FakeLearner(),
                )
            )

    def test_failure_evidence_symlink_rejected(self):
        designer = self.failure_designer()
        asyncio.run(
            self.coordinator().run_one(
                designer=designer,
                evaluator=FakeEvaluator(),
                learner=FakeLearner(),
            )
        )
        path = self.output / "failed-1" / "inference_failure.json"
        saved = self.output / "saved.json"
        path.rename(saved)
        path.symlink_to(saved)
        with self.assertRaisesRegex(CoordinatorError, "unsafe"):
            self.coordinator()


if __name__ == "__main__":
    unittest.main()
