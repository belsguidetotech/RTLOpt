"""Pure schema-contract tests"""

import unittest
from datetime import datetime, timezone

from pydantic import ValidationError

from agents.schemas import (
    ArtifactRef,
    BaselineReport,
    CandidateArtifact,
    CandidateProposal,
    DesignContext,
    EvaluationPolicy,
    EvaluationRequest,
    EvaluationResult,
    FormalResult,
    MetricComparison,
    MetricResult,
    PPAComparison,
    StageResult,
)

HASH_A = "a" * 64
HASH_B = "b" * 64


def artifact(path: str = "artifacts/file.v", sha256: str = HASH_A) -> ArtifactRef:
    return ArtifactRef(path=path, sha256=sha256)


def context() -> DesignContext:
    return DesignContext(
        design_id="counter_12",
        source="RTLLM",
        source_kind="open_source",
        top_module="counter_12",
        manifest=artifact("benchmark/design.toml"),
        golden_rtl_files=(artifact("benchmark/golden.v"),),
        testbenches=(artifact("benchmark/baseline_tb.v"),),
        baseline_report=artifact("reports/baseline_report.json"),
    )


def candidate(**changes: object) -> CandidateArtifact:
    values = {
        "candidate_id": "abc123def456",
        "design_id": "counter_12",
        "top_module": "counter_12",
        "source_format": "designer_proposal",
        "rtl_files": (artifact("experiments/candidate.v", HASH_B),),
    }
    values.update(changes)
    return CandidateArtifact.model_validate(values)


def request(**changes: object) -> EvaluationRequest:
    values = {
        "evaluation_id": "eval-001",
        "campaign_id": "counter12-campaign",
        "attempt_id": "attempt-001",
        "candidate": candidate(),
        "design_context": context(),
        "policy": EvaluationPolicy(),
    }
    values.update(changes)
    return EvaluationRequest.model_validate(values)


def measured(value: float, **changes: object) -> MetricResult:
    values = {
        "status": "MEASURED",
        "value": value,
        "unit": "um2",
        "endpoint": "mapped_pre_layout",
        "method": "Yosys ABC mapping",
        "settings_sha256": HASH_A,
        "evidence": artifact("evidence/mapping.json"),
    }
    values.update(changes)
    return MetricResult.model_validate(values)


def comparison() -> MetricComparison:
    return MetricComparison(
        status="COMPARABLE",
        baseline=measured(100.0),
        candidate=measured(90.0),
        absolute_change=-10,
        relative_change_pct=-10,
    )


def evaluation(**changes: object) -> EvaluationResult:
    values = {
        "request": request(),
        "evaluation_id": "eval-001",
        "campaign_id": "counter12-campaign",
        "attempt_id": "attempt-001",
        "candidate_id": "abc123def456",
        "design_id": "counter_12",
        "created_at_utc": datetime(2026, 11, 8, tzinfo=timezone.utc),
        "overall_status": "INCOMPLETE",
    }
    values.update(changes)
    return EvaluationResult.model_validate(values)


class EvaluationSchemaTests(unittest.TestCase):
    def test_existing_designer_proposal_is_unchanged(self) -> None:
        proposal = CandidateProposal.model_validate(
            {
                "candidate_id": "abc123def456",
                "model": "Qwen",
                "reference_module": "counter_12",
                "reference_rtl": "benchmark/golden.v",
                "spec_path": "benchmark/spec.txt",
                "baseline_report": "reports/baseline.json",
                "rtl_path": "experiments/candidate.v",
                "hypothesis": "Reduce area",
                "parent_sha256": HASH_A,
                "spec_sha256": HASH_A,
                "baseline_report_sha256": HASH_A,
                "candidate_sha256": HASH_B,
                "finish_reason": "stop",
                "repair_count": 0,
                "preflight_status": "PASS",
                "preflight_error": None,
                "validation_errors": [],
                "status": "GENERATED_PREFLIGHT_PASSED",
            }
        )
        self.assertEqual(proposal.candidate_id, "abc123def456")
        self.assertEqual(proposal.rtl_path, "experiments/candidate.v")

    def test_existing_baseline_report_contract_is_unchanged(self) -> None:
        report = BaselineReport.model_validate(
            {
                "schema_version": "1.0",
                "created_at_utc": "2026-11-08T00:00:00+00:00",
                "overall_status": "MAPPED_BASELINE_VALIDATED_PHYSICAL_PPA_PENDING",
                **{
                    field: {}
                    for field in (
                        "design",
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
        )
        self.assertEqual(report.schema_version, "1.0")

    def test_candidate_supports_multiple_normalized_rtl_files(self) -> None:
        item = candidate(
            source_format="rtl_files",
            rtl_files=(artifact("a.v"), artifact("b.sv", HASH_B)),
        )
        self.assertEqual(len(item.rtl_files), 2)

    def test_candidate_rejects_duplicate_files_and_self_parent(self) -> None:
        with self.assertRaises(ValidationError):
            candidate(rtl_files=(artifact("dup.v"), artifact("dup.v", HASH_B)))
        with self.assertRaises(ValidationError):
            candidate(parent_candidate_id="abc123def456")

    def test_candidate_rejects_bad_hash_and_unexpected_fields(self) -> None:
        with self.assertRaises(ValidationError):
            candidate(rtl_files=(artifact("bad.v", "not-a-sha256"),))
        with self.assertRaises(ValidationError):
            candidate(unknown_parameter=True)

    def test_evaluation_request_round_trips_as_json(self) -> None:
        original = request()
        restored = EvaluationRequest.model_validate_json(original.model_dump_json())
        self.assertEqual(restored, original)
        self.assertEqual(restored.schema_version, "1.0")

    def test_evaluation_request_rejects_wrong_reference_identity(self) -> None:
        with self.assertRaisesRegex(ValidationError, "design_id"):
            request(candidate=candidate(design_id="different_design"))
        with self.assertRaisesRegex(ValidationError, "top_module"):
            request(candidate=candidate(top_module="different_top"))

    def test_evaluation_policy_rejects_unavailable_gate_and_duplicate_stage(self) -> None:
        with self.assertRaises(ValidationError):
            EvaluationPolicy(
                enabled_stages=("compilation",), required_gates=("formal_equivalence",)
            )
        with self.assertRaises(ValidationError):
            EvaluationPolicy(enabled_stages=("compilation", "compilation"), required_gates=())
        with self.assertRaises(ValidationError):
            EvaluationPolicy(stage_timeouts_seconds={"unknown_stage": 10})

    def test_evaluation_policy_rejects_invalid_budgets_and_unsafe_ppa(self) -> None:
        with self.assertRaises(ValidationError):
            EvaluationPolicy(total_timeout_seconds=0)
        with self.assertRaises(ValidationError):
            EvaluationPolicy(
                enabled_stages=("compilation", "physical_ppa"),
                required_gates=("compilation",),
            )
        with self.assertRaises(ValidationError):
            EvaluationPolicy(require_physical_ppa_for_eligibility=True)

    def test_stage_result_distinguishes_timeout_from_failure(self) -> None:
        self.assertNotEqual(StageResult(status="TIMEOUT"), StageResult(status="FAIL"))
        with self.assertRaises(ValidationError):
            StageResult(status="PROVED")
        with self.assertRaises(ValidationError):
            StageResult(status="PASS", duration_seconds=-1)

    def test_formal_proof_is_not_simulation_pass(self) -> None:
        self.assertEqual(FormalResult(status="PROVED").status, "PROVED")
        for status in ("FAIL", "TIMEOUT", "INCONCLUSIVE", "ERROR", "NOT_RUN"):
            self.assertNotEqual(FormalResult(status=status).status, "PROVED")
        with self.assertRaises(ValidationError):
            FormalResult(status="PASS")
        with self.assertRaises(ValidationError):
            FormalResult(status="PROVED", counterexample=artifact("counterexample.vcd"))

    def test_measured_metric_requires_evidence_and_provenance(self) -> None:
        self.assertEqual(measured(0).value, 0)
        for missing in ("evidence", "method", "settings_sha256", "endpoint"):
            with self.subTest(missing=missing), self.assertRaises(ValidationError):
                measured(10, **{missing: None})

    def test_unmeasured_metric_cannot_claim_a_value(self) -> None:
        self.assertIsNone(MetricResult(status="NOT_MEASURED", unit="mW").value)
        with self.assertRaises(ValidationError):
            MetricResult(status="NOT_MEASURED", value=0, unit="mW")
        with self.assertRaises(ValidationError):
            MetricResult(status="INVALID", value=5, unit="ns")
        with self.assertRaises(ValidationError):
            measured(float("nan"))

    def test_comparison_requires_identical_units_endpoint_method_and_settings(self) -> None:
        valid = comparison()
        self.assertEqual(valid.absolute_change, -10)
        for field, value in (
            ("unit", "ns"),
            ("endpoint", "routed"),
            ("method", "other tool"),
            ("settings_sha256", HASH_B),
        ):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                MetricComparison(
                    status="COMPARABLE",
                    baseline=measured(100),
                    candidate=measured(90, **{field: value}),
                )

    def test_comparison_cannot_fabricate_improvement(self) -> None:
        with self.assertRaises(ValidationError):
            MetricComparison(
                status="COMPARABLE",
                baseline=measured(100),
                candidate=measured(90),
                relative_change_pct=30,
            )
        with self.assertRaises(ValidationError):
            MetricComparison(
                status="NOT_COMPARABLE",
                baseline=measured(100),
                candidate=measured(90),
                absolute_change=-10,
            )

    def test_verified_candidate_requires_simulation_and_formal_proof(self) -> None:
        passing = {
            "compilation": StageResult(status="PASS"),
            "functional_simulation": StageResult(status="PASS"),
        }
        with self.assertRaisesRegex(ValidationError, "formal proof"):
            evaluation(overall_status="VERIFIED", stages=passing)
        with self.assertRaisesRegex(ValidationError, "functional_simulation"):
            evaluation(
                overall_status="VERIFIED",
                stages={"compilation": StageResult(status="PASS")},
                formal_equivalence=FormalResult(status="PROVED"),
            )
        verified = evaluation(
            overall_status="VERIFIED",
            stages=passing,
            formal_equivalence=FormalResult(status="PROVED"),
        )
        self.assertEqual(verified.overall_status, "VERIFIED")

    def test_evaluation_report_cannot_misattribute_a_candidate_or_request(self) -> None:
        with self.assertRaisesRegex(ValidationError, "candidate_id"):
            evaluation(candidate_id="other-candidate")
        with self.assertRaisesRegex(ValidationError, "campaign_id"):
            evaluation(campaign_id="another-campaign")
        with self.assertRaises(ValidationError):
            evaluation(created_at_utc=datetime(2026, 11, 8))

    def test_eligible_candidate_requires_comparable_ppa(self) -> None:
        passing = {
            "compilation": StageResult(status="PASS"),
            "functional_simulation": StageResult(status="PASS"),
        }
        ready = {"stages": passing, "formal_equivalence": FormalResult(status="PROVED")}
        with self.assertRaisesRegex(ValidationError, "comparable PPA"):
            evaluation(overall_status="ELIGIBLE", **ready)
        result = evaluation(
            overall_status="ELIGIBLE",
            ppa_comparison=PPAComparison(metrics={"mapped_area": comparison()}),
            **ready,
        )
        self.assertEqual(EvaluationResult.model_validate_json(result.model_dump_json()), result)

    def test_eligibility_requires_all_configured_gates(self) -> None:
        inputs = request(
            policy=EvaluationPolicy(
                enabled_stages=(
                    "compilation",
                    "functional_simulation",
                    "formal_equivalence",
                    "technology_mapping",
                ),
                required_gates=(
                    "compilation",
                    "functional_simulation",
                    "formal_equivalence",
                    "technology_mapping",
                ),
            )
        )
        with self.assertRaisesRegex(ValidationError, "technology_mapping"):
            evaluation(
                request=inputs,
                overall_status="ELIGIBLE",
                stages={
                    "compilation": StageResult(status="PASS"),
                    "functional_simulation": StageResult(status="PASS"),
                },
                formal_equivalence=FormalResult(status="PROVED"),
                ppa_comparison=PPAComparison(metrics={"mapped_area": comparison()}),
            )

    def test_physical_eligibility_requires_physical_measurement(self) -> None:
        policy = EvaluationPolicy(
            enabled_stages=(
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "physical_ppa",
            ),
            required_gates=(
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "physical_ppa",
            ),
            require_physical_ppa_for_eligibility=True,
        )
        ready = {
            "request": request(policy=policy),
            "overall_status": "ELIGIBLE",
            "stages": {
                "compilation": StageResult(status="PASS"),
                "functional_simulation": StageResult(status="PASS"),
                "physical_ppa": StageResult(status="PASS"),
            },
            "formal_equivalence": FormalResult(status="PROVED"),
        }
        with self.assertRaisesRegex(ValidationError, "physical PPA metric"):
            evaluation(
                **ready,
                ppa_comparison=PPAComparison(metrics={"mapped_area": comparison()}),
            )
        physical = MetricComparison(
            status="COMPARABLE",
            baseline=measured(100, endpoint="routed"),
            candidate=measured(90, endpoint="routed"),
        )
        result = evaluation(
            **ready,
            ppa_comparison=PPAComparison(metrics={"routed_area": physical}),
        )
        self.assertEqual(result.overall_status, "ELIGIBLE")

    def test_formal_timeout_can_remain_unverified(self) -> None:
        result = evaluation(
            overall_status="UNVERIFIED",
            stages={"functional_simulation": StageResult(status="PASS")},
            formal_equivalence=FormalResult(status="TIMEOUT", reason="Proof budget exhausted"),
            metrics={"physical_power": MetricResult(status="NOT_MEASURED", unit="mW")},
        )
        self.assertEqual(result.formal_equivalence.status, "TIMEOUT")
        self.assertIsNone(result.metrics["physical_power"].value)


if __name__ == "__main__":
    unittest.main()
