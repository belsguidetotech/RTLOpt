"""Deterministic Evaluator tests, using fake EDA adapters instead of tools."""

import json
import tempfile
import unittest
from pathlib import Path

from agents.candidate_validation import CandidateValidationError
from agents.context import artifact_ref
from agents.evaluation_engine import EvaluationEngine
from agents.schemas import (
    ArtifactRef,
    CandidateArtifact,
    DesignContext,
    EvaluationPolicy,
    EvaluationRequest,
    EvaluationResult,
)

HASH = "a" * 64
MAPPED_METHOD = "Yosys and ABC Liberty technology mapping (pre-layout)"


def _mapping_report(
    area: float, *, library: str = HASH, version: str = "Yosys test-version"
) -> dict:
    return {
        "status": "PASS",
        "method": MAPPED_METHOD,
        "tool_version": version,
        "liberty": {"path": "/trusted/cells.lib", "sha256": library},
        "statistics": {"standard_cell_area_um2": area},
    }


class FakeAdapter:
    def __init__(self, **overrides):
        self.results = {
            "compilation": {"status": "PASS", "tool": "iverilog"},
            "functional_simulation": {"status": "PASS", "tool": "iverilog/vvp"},
            "formal_equivalence": {"status": "PASS", "tool": "eqy"},
            "generic_synthesis": {"status": "PASS", "tool": "yosys"},
            "technology_mapping": _mapping_report(90),
        }
        self.results.update(overrides)
        self.calls: list[str] = []

    def _run(self, name):
        self.calls.append(name)
        value = self.results[name]
        if isinstance(value, Exception):
            raise value
        return value

    def run_compilation(self, **kwargs):
        return self._run("compilation")

    def run_simulation(self, **kwargs):
        return self._run("functional_simulation")

    def run_formal(self, **kwargs):
        return self._run("formal_equivalence")

    def run_generic_synthesis(self, **kwargs):
        return self._run("generic_synthesis")

    def run_mapped_synthesis(self, **kwargs):
        return self._run("technology_mapping")


class EvaluationEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.baseline_path = self.root / "baseline.json"
        baseline = {
            "schema_version": "1.0",
            "created_at_utc": "2026-11-09T00:00:00+00:00",
            "overall_status": "MAPPED_BASELINE_VALIDATED_PHYSICAL_PPA_PENDING",
            "design": {"id": "counter_12", "top_module": "counter_12"},
            **{
                name: {}
                for name in (
                    "compilation",
                    "functional_validation",
                    "generic_synthesis",
                    "formal_equivalence",
                    "physical_ppa",
                    "power",
                    "energy",
                    "reproducibility",
                )
            },
            "technology_mapping": _mapping_report(100),
        }
        self.baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
        self.context = DesignContext(
            design_id="counter_12",
            source="RTLLM",
            source_kind="open_source",
            top_module="counter_12",
            manifest=ArtifactRef(path="/trusted/design.toml", sha256=HASH),
            golden_rtl_files=(ArtifactRef(path="/trusted/golden.v", sha256=HASH),),
            baseline_report=artifact_ref(self.baseline_path),
        )
        self.candidate = CandidateArtifact(
            candidate_id="abc123def456",
            design_id="counter_12",
            top_module="counter_12",
            source_format="rtl_files",
            rtl_files=(ArtifactRef(path="candidate.v", sha256=HASH),),
        )

    def request(self, **policy_changes) -> EvaluationRequest:
        values = {
            "enabled_stages": (
                "input_validation",
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "generic_synthesis",
            ),
        }
        values.update(policy_changes)
        return EvaluationRequest(
            evaluation_id="eval-001",
            campaign_id="campaign-001",
            attempt_id="attempt-001",
            candidate=self.candidate,
            design_context=self.context,
            policy=EvaluationPolicy(**values),
        )

    def evaluate(self, fake: FakeAdapter, request: EvaluationRequest | None = None, **kwargs):
        engine = EvaluationEngine(adapter_factory=lambda req, candidate_root: fake)
        return engine.evaluate(
            request or self.request(),
            candidate_root=self.root,
            testbench_top="counter_12_tb",
            success_marker="Your Design Passed",
            **kwargs,
        )

    def test_verified_evaluation_preserves_reports_and_oracle(self) -> None:
        fake = FakeAdapter()
        result, path = self.evaluate(fake)
        self.assertEqual(result.overall_status, "VERIFIED")
        self.assertEqual(result.formal_equivalence.status, "PROVED")
        self.assertIsNotNone(path)
        self.assertTrue(path.is_file())
        self.assertEqual(EvaluationResult.model_validate_json(path.read_text()), result)
        self.assertEqual(
            fake.calls,
            ["compilation", "functional_simulation", "formal_equivalence", "generic_synthesis"],
        )
        oracle = json.loads((path.parent / "evidence" / "oracle.json").read_text())
        self.assertEqual(oracle["success_marker"], "Your Design Passed")
        self.assertEqual(result.stages["input_validation"].status, "PASS")

    def test_inconclusive_formal_result_is_never_a_proof(self) -> None:
        fake = FakeAdapter(formal_equivalence={"status": "NOT_PROVEN", "tool": "eqy"})
        result, _ = self.evaluate(fake)
        self.assertEqual(result.formal_equivalence.status, "INCONCLUSIVE")
        self.assertEqual(result.stages["formal_equivalence"].status, "INCONCLUSIVE")
        self.assertEqual(result.overall_status, "UNVERIFIED")
        self.assertEqual(result.stages["generic_synthesis"].status, "NOT_RUN")
        self.assertEqual(fake.calls, ["compilation", "functional_simulation", "formal_equivalence"])

    def test_failed_simulation_stops_formal_and_synthesis(self) -> None:
        fake = FakeAdapter(functional_simulation={"status": "FAIL"})
        result, _ = self.evaluate(fake)
        self.assertEqual(result.overall_status, "REJECTED")
        self.assertEqual(result.formal_equivalence.status, "NOT_RUN")
        self.assertEqual(result.stages["formal_equivalence"].status, "NOT_RUN")
        self.assertEqual(fake.calls, ["compilation", "functional_simulation"])

    def test_formal_timeout_remains_incomplete_not_verified(self) -> None:
        fake = FakeAdapter(formal_equivalence={"status": "TIMEOUT"})
        result, _ = self.evaluate(fake)
        self.assertEqual(result.formal_equivalence.status, "TIMEOUT")
        self.assertEqual(result.overall_status, "INCOMPLETE")

    def test_unrecognized_formal_status_is_error(self) -> None:
        result, _ = self.evaluate(FakeAdapter(formal_equivalence={"status": "MAYBE"}))
        self.assertEqual(result.overall_status, "ERROR")
        self.assertEqual(result.formal_equivalence.status, "ERROR")

    def test_stage_exception_is_reported_and_preserved(self) -> None:
        result, path = self.evaluate(FakeAdapter(compilation=RuntimeError("missing tool")))
        self.assertEqual(result.overall_status, "ERROR")
        self.assertIn("missing tool", result.stages["compilation"].reason)
        self.assertTrue(path.is_file())

    def test_mapped_area_is_eligible_only_under_matching_settings(self) -> None:
        policy = self.request(
            enabled_stages=(
                "input_validation",
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "generic_synthesis",
                "technology_mapping",
            )
        )
        result, _ = self.evaluate(FakeAdapter(), policy, liberty="/trusted/cells.lib")
        self.assertEqual(result.overall_status, "ELIGIBLE")
        self.assertEqual(result.metrics["mapped_standard_cell_area_um2"].value, 90)
        comparison = result.ppa_comparison.metrics["mapped_standard_cell_area_um2"]
        self.assertEqual(comparison.status, "COMPARABLE")
        self.assertEqual(comparison.relative_change_pct, -10)

    def test_mismatched_mapping_settings_cannot_claim_improvement(self) -> None:
        policy = self.request(
            enabled_stages=(
                "input_validation",
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "technology_mapping",
            )
        )
        fake = FakeAdapter(technology_mapping=_mapping_report(80, library="b" * 64))
        result, _ = self.evaluate(fake, policy, liberty="/trusted/cells.lib")
        self.assertEqual(result.overall_status, "VERIFIED")
        comparison = result.ppa_comparison.metrics["mapped_standard_cell_area_um2"]
        self.assertEqual(comparison.status, "NOT_COMPARABLE")
        self.assertIsNone(comparison.relative_change_pct)

    def test_no_liberty_means_no_mapped_ppa_claim(self) -> None:
        policy = self.request(
            enabled_stages=(
                "input_validation",
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "technology_mapping",
            )
        )
        result, _ = self.evaluate(FakeAdapter(), policy)
        self.assertEqual(result.stages["technology_mapping"].status, "NOT_RUN")
        self.assertIsNone(result.ppa_comparison)
        self.assertEqual(result.overall_status, "VERIFIED")

    def test_missing_required_mapping_is_incomplete_even_when_formal_proved(self) -> None:
        policy = self.request(
            enabled_stages=(
                "input_validation",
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
        result, _ = self.evaluate(FakeAdapter(), policy)
        self.assertEqual(result.formal_equivalence.status, "PROVED")
        self.assertEqual(result.stages["technology_mapping"].status, "NOT_RUN")
        self.assertEqual(result.overall_status, "INCOMPLETE")

    def test_physical_backend_is_explicitly_not_run(self) -> None:
        policy = self.request(
            enabled_stages=(
                "input_validation",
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
        result, _ = self.evaluate(FakeAdapter(), policy)
        self.assertEqual(result.stages["physical_ppa"].status, "NOT_RUN")
        self.assertEqual(result.overall_status, "INCOMPLETE")
        self.assertIsNone(result.ppa_comparison)
        self.assertEqual(result.metrics["power_mw"].status, "NOT_MEASURED")
        self.assertIsNone(result.metrics["critical_path_delay_ns"].value)
        self.assertIsNone(result.metrics["energy_pj_per_operation"].value)

    def test_unknown_stage_is_not_silently_omitted(self) -> None:
        policy = self.request(
            enabled_stages=(
                "input_validation",
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "assertion_simulation",
            )
        )
        result, _ = self.evaluate(FakeAdapter(), policy)
        self.assertEqual(result.stages["assertion_simulation"].status, "NOT_RUN")

    def test_input_validation_failure_does_not_write_to_untrusted_root(self) -> None:
        def reject(request, candidate_root):
            raise CandidateValidationError("Candidate hash mismatch")

        engine = EvaluationEngine(adapter_factory=reject)
        result, path = engine.evaluate(
            self.request(),
            candidate_root=self.root,
            testbench_top="counter_12_tb",
            success_marker="PASS",
        )
        self.assertEqual(result.overall_status, "INVALID_INPUT")
        self.assertIsNone(path)
        self.assertFalse((self.root / "evaluations").exists())

    def test_repeated_evaluation_id_does_not_overwrite_evidence(self) -> None:
        self.evaluate(FakeAdapter())
        with self.assertRaises(FileExistsError):
            self.evaluate(FakeAdapter())

    def test_disabling_stop_rule_keeps_diagnostics_but_rejects_failure(self) -> None:
        policy = self.request(stop_on_first_failure=False)
        fake = FakeAdapter(functional_simulation={"status": "FAIL"})
        result, _ = self.evaluate(fake, policy)
        self.assertEqual(result.overall_status, "REJECTED")
        self.assertIn("generic_synthesis", fake.calls)

    def test_total_budget_exhaustion_skips_tool_calls(self) -> None:
        fake = FakeAdapter()
        clock = iter((0, 2, 3, 4))
        engine = EvaluationEngine(
            adapter_factory=lambda request, candidate_root: fake,
            monotonic=lambda: next(clock),
        )
        policy = self.request(total_timeout_seconds=1)
        result, _ = engine.evaluate(
            policy,
            candidate_root=self.root,
            testbench_top="counter_12_tb",
            success_marker="PASS",
        )
        self.assertEqual(result.overall_status, "INCOMPLETE")
        self.assertEqual(result.stages["compilation"].status, "TIMEOUT")
        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()
