"""Candidate validation and rtlbaseline adapter tests without launching EDA tools."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agents.candidate_validation import CandidateValidationError, validate_candidate
from agents.context import artifact_ref, load_design_context
from agents.evaluation_tools import CandidateToolAdapter
from agents.schemas import (
    ArtifactRef,
    CandidateArtifact,
    DesignContext,
    EvaluationPolicy,
    EvaluationRequest,
)
from rtlbaseline.stages.compile import compile_rtl


class CandidateAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.benchmark = self.root / "benchmarks" / "counter_12"
        self.candidate_root = self.root / "experiments" / "attempt-001"
        self.benchmark.mkdir(parents=True)
        self.candidate_root.mkdir(parents=True)
        self.output = self.candidate_root / "evidence"

        self.manifest = self.benchmark / "design.toml"
        self.manifest.write_text(
            "\n".join(
                [
                    "[design]",
                    'id = "counter_12"',
                    'source = "RTLLM"',
                    'source_kind = "open_source"',
                    'top_module = "counter_12"',
                    "[files]",
                    'rtl = ["golden.v"]',
                    'testbenches = ["baseline_tb.v"]',
                    'specification = "spec.txt"',
                    "",
                ]
            ),
            encoding="utf-8",
        )
        self.golden = self.benchmark / "golden.v"
        self.golden.write_text("module counter_12; endmodule\n", encoding="utf-8")
        self.testbench = self.benchmark / "baseline_tb.v"
        self.testbench.write_text("module counter_12_tb; endmodule\n", encoding="utf-8")
        self.spec = self.benchmark / "spec.txt"
        self.spec.write_text("A counter specification\n", encoding="utf-8")
        self.baseline = self.root / "reports" / "baseline_report.json"
        self.baseline.parent.mkdir(parents=True)
        self.baseline_report = {
            "schema_version": "1.0",
            "created_at_utc": "2026-11-09T00:00:00+00:00",
            "overall_status": "GENERIC_BASELINE_VALIDATED_PHYSICAL_PPA_PENDING",
            "design": {"id": "counter_12", "top_module": "counter_12"},
            **{
                name: {}
                for name in (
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
        self.baseline.write_text(json.dumps(self.baseline_report), encoding="utf-8")
        self.candidate_file = self.candidate_root / "candidate.v"
        self.candidate_file.write_text("module counter_12; wire x; endmodule\n", encoding="utf-8")

        self.context = DesignContext(
            design_id="counter_12",
            source="RTLLM",
            source_kind="open_source",
            top_module="counter_12",
            manifest=artifact_ref(self.manifest),
            golden_rtl_files=(artifact_ref(self.golden),),
            specification=artifact_ref(self.spec),
            testbenches=(artifact_ref(self.testbench),),
            baseline_report=artifact_ref(self.baseline),
        )
        self.candidate = CandidateArtifact(
            candidate_id="abc123def456",
            design_id="counter_12",
            top_module="counter_12",
            source_format="rtl_files",
            rtl_files=(artifact_ref(self.candidate_file),),
        )
        self.request = EvaluationRequest(
            evaluation_id="eval-001",
            campaign_id="campaign-001",
            attempt_id="attempt-001",
            candidate=self.candidate,
            design_context=self.context,
            policy=EvaluationPolicy(),
        )

    def _validate(self, request: EvaluationRequest | None = None):
        return validate_candidate(request or self.request, candidate_root=self.candidate_root)

    def test_valid_candidate_has_distinct_reference_and_candidate_configs(self) -> None:
        result = self._validate()
        self.assertEqual(result.reference_config.rtl_files, (self.golden,))
        self.assertEqual(result.candidate_config.rtl_files, (self.candidate_file,))
        self.assertEqual(result.reference_config.testbenches, (self.testbench,))
        self.assertEqual(result.candidate_config.testbenches, (self.testbench,))
        self.assertEqual(result.candidate_files, (self.candidate_file,))

    def test_detects_modified_candidate_bytes(self) -> None:
        self.candidate_file.write_text("module counter_12; endmodule\n", encoding="utf-8")
        with self.assertRaisesRegex(CandidateValidationError, "Candidate RTL SHA-256"):
            self._validate()

    def test_detects_modified_frozen_reference_inputs(self) -> None:
        for file in (self.golden, self.testbench, self.spec, self.baseline, self.manifest):
            with self.subTest(file=file.name):
                original = file.read_bytes()
                file.write_bytes(original + b"changed")
                with self.assertRaisesRegex(CandidateValidationError, "SHA-256 mismatch"):
                    self._validate()
                file.write_bytes(original)

    def test_candidate_path_must_stay_inside_attempt_root(self) -> None:
        outside = self.root / "outside.v"
        outside.write_text("module counter_12; endmodule\n", encoding="utf-8")
        changed = self.candidate.model_copy(update={"rtl_files": (artifact_ref(outside),)})
        request = self.request.model_copy(update={"candidate": changed})
        with self.assertRaisesRegex(CandidateValidationError, "escapes candidate root"):
            self._validate(request)

    def test_candidate_root_cannot_overlap_benchmark(self) -> None:
        with self.assertRaisesRegex(CandidateValidationError, "overlaps frozen"):
            validate_candidate(self.request, candidate_root=self.root)
        with self.assertRaisesRegex(CandidateValidationError, "overlaps frozen"):
            validate_candidate(self.request, candidate_root=self.benchmark)

    def test_symlink_candidate_is_rejected(self) -> None:
        linked = self.candidate_root / "linked.v"
        linked.symlink_to(self.candidate_file)
        linked_ref = ArtifactRef(path=str(linked), sha256=artifact_ref(self.candidate_file).sha256)
        changed = self.candidate.model_copy(update={"rtl_files": (linked_ref,)})
        request = self.request.model_copy(update={"candidate": changed})
        with self.assertRaisesRegex(CandidateValidationError, "symlinks are not allowed"):
            self._validate(request)

    def test_non_rtl_candidate_file_is_rejected(self) -> None:
        extra = self.candidate_root / "candidate.txt"
        extra.write_text("not RTL\n", encoding="utf-8")
        changed = self.candidate.model_copy(update={"rtl_files": (artifact_ref(extra),)})
        with self.assertRaisesRegex(CandidateValidationError, "must be a .v or .sv"):
            self._validate(self.request.model_copy(update={"candidate": changed}))

    def test_manifest_identity_must_match_frozen_context(self) -> None:
        changed = self.context.model_copy(update={"source_kind": "proprietary"})
        request = self.request.model_copy(update={"design_context": changed})
        with self.assertRaisesRegex(CandidateValidationError, "source_kind"):
            self._validate(request)

    def test_baseline_context_rejects_mismatched_design_id(self) -> None:
        self.assertEqual(load_design_context(self.manifest, self.baseline).design_id, "counter_12")
        self.baseline_report["design"]["id"] = "different_design"
        self.baseline.write_text(json.dumps(self.baseline_report), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Baseline design_id mismatch"):
            load_design_context(self.manifest, self.baseline)

    @patch("agents.evaluation_tools.compile_rtl", return_value={"status": "PASS"})
    def test_compilation_adapter_uses_candidate_not_golden(self, run_compilation) -> None:
        adapter = CandidateToolAdapter.from_request(
            self.request, candidate_root=self.candidate_root
        )
        result = adapter.run_compilation(log_dir=self.output, timeout=10)
        self.assertEqual(result["status"], "PASS")
        config = run_compilation.call_args.args[0]
        self.assertEqual(config.rtl_files, (self.candidate_file,))
        self.assertEqual(config.testbenches, (self.testbench,))
        self.assertEqual(run_compilation.call_args.kwargs["working_dir"], self.candidate_root)

    @patch("agents.evaluation_tools.simulate_rtl", return_value={"status": "PASS"})
    def test_simulation_adapter_uses_frozen_testbench(self, run_simulation) -> None:
        adapter = CandidateToolAdapter.from_request(
            self.request, candidate_root=self.candidate_root
        )
        adapter.run_simulation(
            testbench_top="counter_12_tb", success_marker="PASS", log_dir=self.output
        )
        config = run_simulation.call_args.args[0]
        self.assertEqual(config.rtl_files, (self.candidate_file,))
        self.assertEqual(config.testbenches, (self.testbench,))
        self.assertEqual(run_simulation.call_args.kwargs["working_dir"], self.candidate_root)

    @patch("agents.evaluation_tools.check_equivalence", return_value={"status": "NOT_PROVEN"})
    def test_formal_adapter_preserves_uncertain_status(self, run_formal) -> None:
        adapter = CandidateToolAdapter.from_request(
            self.request, candidate_root=self.candidate_root
        )
        result = adapter.run_formal(log_dir=self.output)
        self.assertEqual(result["status"], "NOT_PROVEN")
        config = run_formal.call_args.args[0]
        self.assertEqual(config.rtl_files, (self.golden,))
        self.assertEqual(run_formal.call_args.kwargs["candidate_files"], (self.candidate_file,))

    @patch("agents.evaluation_tools.synthesize_generic", return_value={"status": "PASS"})
    def test_generic_synthesis_adapter_uses_candidate(self, run_synthesis) -> None:
        adapter = CandidateToolAdapter.from_request(
            self.request, candidate_root=self.candidate_root
        )
        adapter.run_generic_synthesis(log_dir=self.output)
        self.assertEqual(run_synthesis.call_args.args[0].rtl_files, (self.candidate_file,))
        self.assertEqual(run_synthesis.call_args.kwargs["working_dir"], self.candidate_root)

    @patch("agents.evaluation_tools.synthesize_mapped", return_value={"status": "PASS"})
    def test_mapped_synthesis_uses_trusted_liberty(self, run_synthesis) -> None:
        lib = self.root / "technology.lib"
        lib.write_text("library(test) {}\n", encoding="utf-8")
        adapter = CandidateToolAdapter.from_request(
            self.request, candidate_root=self.candidate_root
        )
        adapter.run_mapped_synthesis(liberty=lib, log_dir=self.output)
        self.assertEqual(run_synthesis.call_args.kwargs["liberty"], lib)
        self.assertEqual(run_synthesis.call_args.args[0].rtl_files, (self.candidate_file,))
        self.assertEqual(run_synthesis.call_args.kwargs["working_dir"], self.candidate_root)
        candidate_lib = self.candidate_root / "candidate.lib"
        candidate_lib.write_text("library(test) {}\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "trusted file"):
            adapter.run_mapped_synthesis(liberty=candidate_lib, log_dir=self.output)

    @patch("agents.evaluation_tools.compile_rtl")
    def test_adapter_rejects_mutation_between_stages(self, run_compilation) -> None:
        adapter = CandidateToolAdapter.from_request(
            self.request, candidate_root=self.candidate_root
        )
        self.candidate_file.write_text("module changed; endmodule\n", encoding="utf-8")
        with self.assertRaises(CandidateValidationError):
            adapter.run_compilation(log_dir=self.output)
        run_compilation.assert_not_called()

    @patch("agents.evaluation_tools.compile_rtl")
    def test_adapter_rejects_candidate_mutation_during_a_stage(self, run_compilation) -> None:
        adapter = CandidateToolAdapter.from_request(
            self.request, candidate_root=self.candidate_root
        )

        def mutate_candidate(*args, **kwargs):
            self.candidate_file.write_text("module modified; endmodule\n", encoding="utf-8")
            return {"status": "PASS"}

        run_compilation.side_effect = mutate_candidate
        with self.assertRaisesRegex(CandidateValidationError, "SHA-256 mismatch"):
            adapter.run_compilation(log_dir=self.output)

    @patch("agents.evaluation_tools.compile_rtl")
    def test_adapter_rejects_unsafe_output_location_and_timeout(self, run_compilation) -> None:
        adapter = CandidateToolAdapter.from_request(
            self.request, candidate_root=self.candidate_root
        )
        with self.assertRaisesRegex(ValueError, "output directory overlaps"):
            adapter.run_compilation(log_dir=self.benchmark)
        with self.assertRaisesRegex(ValueError, "inside the candidate attempt"):
            adapter.run_compilation(log_dir=self.root / "unrelated-output")
        with self.assertRaisesRegex(ValueError, "positive finite"):
            adapter.run_compilation(log_dir=self.output, timeout=float("inf"))
        run_compilation.assert_not_called()

    @patch("rtlbaseline.stages.compile.get_tool_version", return_value="test-version")
    @patch("rtlbaseline.stages.compile.run_tool")
    def test_baseline_compile_supports_out_of_tree_candidate(self, run_tool, _version) -> None:
        run_tool.return_value = SimpleNamespace(status="PASS", to_dict=lambda: {"status": "PASS"})
        validated = self._validate()
        result = compile_rtl(validated.candidate_config, log_dir=self.output)
        self.assertEqual(result["rtl_files"][0]["path"], str(self.candidate_file))
        self.assertEqual(run_tool.call_args.kwargs["cwd"], self.benchmark)


if __name__ == "__main__":
    unittest.main()
