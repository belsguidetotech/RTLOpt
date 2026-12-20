"""Deterministic feature regressions; no model or EDA calls."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from agents.correctness_guidance import (
    hypothesis_response_requirements,
    next_attempt_guidance,
    reference_contract,
    validate_hypothesis,
)
from agents.formal_diagnostics import trace_excerpt
from agents.optimization_experience import experience_bundle
from agents.schemas import ArtifactRef, ExperimentSettings


def ref(path):
    return ArtifactRef(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


class CorrectnessGuidanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        refs = []
        for name in ("design.toml", "gold.v", "tb.v", "spec.md"):
            path = self.root / name
            path.write_text(name)
            refs.append(ref(path))
        self.context = SimpleNamespace(
            manifest=refs[0],
            golden_rtl_files=(refs[1],),
            testbenches=(refs[2],),
            specification=refs[3],
            constraints=None,
            workload=None,
            top_module="gold",
        )

    def test_f11_bound_contract_and_stale_inputs(self):
        contract = reference_contract(self.context)
        self.assertEqual(len(contract.sources), 4)
        self.assertEqual(len(contract.invariants), 4)
        self.assertTrue(all(i.evidence_kind == "STRUCTURAL" for i in contract.invariants))
        self.assertEqual(contract.sha256, reference_contract(self.context).sha256)
        self.assertIn("behavioral_contract", ExperimentSettings.model_fields)
        (self.root / "gold.v").write_text("changed")
        with self.assertRaises(ValueError):
            reference_contract(self.context)
        with self.assertRaises(ValueError):
            contract.validate_current()

    def test_f12_hypothesis_schema_does_not_accept_proof_claims(self):
        contract = reference_contract(self.context).model_dump(mode="json")
        hypothesis = {
            "transformation": "Share identical logic",
            "obligation_ids": ["BEHAVIOR", "INTERFACE"],
            "expected_ppa_effect_unverified": "Possibly less area",
            "correctness_risks": "Reset semantics",
            "verification_plan": "Run frozen simulation and EQY",
        }
        self.assertEqual(
            json.loads(validate_hypothesis(json.dumps(hypothesis), contract)), hypothesis
        )
        for key, value in (("obligation_ids", ["invented"]), ("formal_status", "PROVED")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_hypothesis(json.dumps({**hypothesis, key: value}), contract)

    def test_hypothesis_requirements_and_safe_validation_diagnostics(self):
        contract = reference_contract(self.context).model_dump(mode="json")
        prompt = hypothesis_response_requirements(contract)
        for invariant in contract["invariants"]:
            self.assertIn(f'"{invariant["invariant_id"]}"', prompt)
        self.assertIn("nonempty array of unique strings", prompt)
        hypothesis = {
            "transformation": "Share identical logic",
            "obligation_ids": ["BEHAVIOR"],
            "expected_ppa_effect_unverified": "Possibly less area",
            "correctness_risks": "Reset semantics",
            "verification_plan": "Run frozen simulation and EQY",
        }
        invalid = {**hypothesis, "correctness_risks": ["PRIVATE_RESPONSE_CONTENT"]}
        with self.assertRaisesRegex(ValueError, "correctness_risks: string_type") as failure:
            validate_hypothesis(json.dumps(invalid), contract)
        self.assertNotIn("PRIVATE_RESPONSE_CONTENT", str(failure.exception))
        with self.assertRaisesRegex(ValueError, "<object>: json_invalid"):
            validate_hypothesis("PRIVATE_RESPONSE_CONTENT", contract)
        for ids in (["BEHAVIOR", "BEHAVIOR"], ["INVENTED"]):
            with self.assertRaisesRegex(ValueError, "Unknown or duplicate"):
                validate_hypothesis(json.dumps({**hypothesis, "obligation_ids": ids}), contract)
        with self.assertRaisesRegex(ValueError, "obligation_ids: too_short"):
            validate_hypothesis(json.dumps({**hypothesis, "obligation_ids": []}), contract)

    def test_f13_failure_and_inconclusive_are_distinct(self):
        for latest, expected in (
            (None, "OPTIMIZE"),
            ({"stages": {"functional_simulation": "FAIL"}}, "REPAIR_OR_REGENERATE"),
            ({"formal_status": "FAIL"}, "REPAIR_OR_REGENERATE"),
            ({"formal_status": "INCONCLUSIVE"}, "DIAGNOSE_OR_REGENERATE"),
            (
                {"formal_status": "NOT_RUN", "stages": {"compilation": "FAIL"}},
                "REPAIR_OR_REGENERATE",
            ),
            ({"formal_status": "PROVED"}, "OPTIMIZE"),
        ):
            with self.subTest(latest=latest):
                self.assertEqual(next_attempt_guidance(latest)["mode"], expected)

    def test_f14_hash_checked_bounded_diagnostic(self):
        trace = self.root / "trace.vcd"
        trace.write_text("header\n" + "x" * 3000 + "\nend")
        original = ref(trace)
        diagnostic = trace_excerpt(original, self.root, max_chars=256)
        self.assertEqual(diagnostic["kind"], "TOOL_TRACE_UNREPLAYED")
        self.assertEqual(diagnostic["sha256"], original.sha256)
        self.assertLessEqual(len(diagnostic["prefix"]) + len(diagnostic["suffix"]), 256)
        self.assertIsNone(trace_excerpt(None, self.root))
        child = self.root / "child"
        child.mkdir()
        with self.assertRaises(ValueError):
            trace_excerpt(original, child)
        alias = self.root / "alias.vcd"
        alias.symlink_to(trace)
        with self.assertRaises(ValueError):
            trace_excerpt(ref(alias), self.root)
        trace.write_text("changed")
        with self.assertRaises(ValueError):
            trace_excerpt(original, self.root)

    def test_f15_parent_requires_proved_local_candidate(self):
        contract = reference_contract(self.context)
        parent = {
            "candidate_id": "winner",
            "evaluation_status": "VERIFIED",
            "formal_status": "PROVED",
        }
        report = {
            "settings_sha256": "same",
            "metrics": {"area": {"baseline": 10, "candidate": 9}},
        }
        measured = [{"candidate_id": "winner", "report": report}]
        kwargs = dict(parent_policy="pareto", max_chars=65536, behavioral_contract=contract)
        context = json.loads(experience_bundle([parent], measured, {"area": -1}, **kwargs))
        self.assertEqual(context["selected_parent"]["candidate_id"], "winner")
        self.assertEqual(context["measured_summary"]["verdict"], "IMPROVEMENT")
        with self.assertRaises(ValueError):
            experience_bundle(
                [{**parent, "formal_status": "INCONCLUSIVE"}], measured, {"area": -1}, **kwargs
            )

    def test_f11_f15_context_hash_input_and_advisory_failed_attempt(self):
        contract = reference_contract(self.context)
        failed = {
            "candidate_id": "failed",
            "formal_status": "INCONCLUSIVE",
            "evaluation_status": "UNVERIFIED",
            "rtl": "module gold; endmodule",
        }
        kwargs = dict(parent_policy="pareto", max_chars=65536, behavioral_contract=contract)
        first = experience_bundle([failed], [], {}, **kwargs)
        self.assertEqual(first, experience_bundle([failed], [], {}, **kwargs))
        context = json.loads(first)
        self.assertEqual(context["behavioral_contract_sha256"], contract.sha256)
        self.assertEqual(context["next_attempt"]["mode"], "DIAGNOSE_OR_REGENERATE")
        self.assertEqual(context["selected_parent"]["kind"], "GOLDEN")
        self.assertEqual(context["measured_summary"]["verdict"], "NOT_MEASURED")
        self.assertEqual(context["latest_attempt"]["rtl"], failed["rtl"])
        (self.root / "spec.md").write_text("changed")
        with self.assertRaises(ValueError):
            experience_bundle([failed], [], {}, **kwargs)


if __name__ == "__main__":
    unittest.main()
