"""Offline grading tests. Fixtures are not benchmark designs or oracles."""

import tempfile
import unittest
from pathlib import Path

from scripts.benchmark.grade import TASKS, checked, grade_attempt, inference_totals, sha, task
from scripts.benchmark.review_blocked import compare_netlists


def evaluation(formal="PROVED"):
    return {
        "stages": {
            name: {"status": "PASS"}
            for name in (
                "input_validation",
                "compilation",
                "functional_simulation",
                "generic_synthesis",
            )
        },
        "formal_equivalence": {"status": formal},
    }


def worker(power=9, area=10, slack=2):
    settings = "a" * 64
    fields = {
        "estimated_power_mw": (10, power),
        "final_stdcell_area_um2": (10, area),
        "setup_wns_ns": (2, slack),
    }
    return {
        "schema_version": "rtlrecipe.ppa_result.v1",
        "status": "PASS",
        "verification_status": "PASS",
        "evidence_level": "worker_validated_results_only",
        "energy": {"status": "NOT_MEASURED"},
        "gates": {
            name: "PASS"
            for name in (
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "generic_synthesis",
            )
        },
        "settings_sha256": settings,
        "verification_sha256": "b" * 64,
        "manifest_sha256": "c" * 64,
        "physical_profile": "combinational_io",
        "run_id": "unit-test-only",
        "metrics": {
            name: {
                "baseline": base,
                "candidate": cand,
                "absolute_change": cand - base,
                "relative_change_pct": 100 * (cand - base) / base,
                "endpoint": "post_route",
                "status": "COMPARABLE",
                "settings_sha256": settings,
            }
            for name, (base, cand) in fields.items()
        },
    }


def grade(ev=None, report=None):
    return grade_attempt(
        ev,
        report,
        provenance=True,
        budget=task("PARTIAL", "test"),
        disposition="EVALUATED",
        reason=None,
    )["tasks"]


def netlist(src):
    return {
        "creator": "test",
        "modules": {
            "top": {
                "attributes": {"src": src},
                "ports": {"y": {"direction": "output", "bits": [2]}},
                "cells": {
                    "r": {
                        "attributes": {"src": src},
                        "type": "$dff",
                        "parameters": {"WIDTH": "1", "CLK_POLARITY": "1"},
                        "connections": {"D": [3], "Q": [2], "CLK": [4]},
                    }
                },
                "netnames": {"y": {"bits": [2], "attributes": {"init": "0", "src": src}}},
            }
        },
    }


class BenchmarkTests(unittest.TestCase):
    def test_task_taxonomy_and_missing_evidence(self):
        self.assertEqual(len(TASKS), 14)
        self.assertEqual(len({r[1] for r in TASKS}), 8)
        rows = grade()
        self.assertEqual(rows["T02"]["status"], "NOT_RUN")
        for tid in ("T03", "T05", "T08", "T11", "T12", "T14"):
            self.assertEqual(rows[tid]["status"], "NOT_MEASURED")

    def test_worker_metrics_are_not_energy_or_drc_or_promotion(self):
        rows = grade(evaluation(), worker())
        self.assertEqual(rows["T09"]["status"], "PASS")
        self.assertEqual(rows["T10"]["status"], "PARTIAL")
        self.assertEqual(rows["T11"]["status"], "MEASURED")
        self.assertEqual(rows["T12"]["status"], "NOT_MEASURED")
        self.assertEqual(rows["T14"]["status"], "IMPROVEMENT")
        self.assertFalse(rows["T14"]["promotion_eligible"])

    def test_tradeoff_and_negative_slack(self):
        rows = grade(evaluation(), worker(area=11, slack=-1))
        self.assertEqual(rows["T09"]["status"], "FAIL")
        self.assertEqual(rows["T14"]["status"], "TRADEOFF")

    def test_formal_gate_cannot_be_weakened(self):
        with self.assertRaisesRegex(ValueError, "locally verified"):
            grade(evaluation("INCONCLUSIVE"), worker())
        rows = grade(evaluation("INCONCLUSIVE"))
        self.assertEqual(rows["T06"]["status"], "INCONCLUSIVE")
        self.assertEqual(rows["T14"]["status"], "NOT_MEASURED")

    def test_worker_contract_rejects_bad_delta(self):
        bad = worker()
        bad["metrics"]["estimated_power_mw"]["absolute_change"] = 8
        with self.assertRaisesRegex(ValueError, "Invalid delta"):
            grade(evaluation(), bad)

    def test_digest_rejects_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / "receipt.json"
            path.write_bytes(b"{}")
            ref = {"path": str(path), "sha256": sha(b"{}")}
            self.assertEqual(checked(ref, root=root), b"{}")
            path.write_bytes(b'{"changed":true}')
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                checked(ref, root=root)

    def test_missing_cost_not_zero(self):
        calls = [{"usage": {"total_tokens": 5}, "cost_usd": None}]
        self.assertEqual(inference_totals(calls)["recorded_total_tokens"], 5)
        self.assertIsNone(inference_totals(calls)["recorded_cost_usd"])
        self.assertIsNone(inference_totals([])["recorded_total_tokens"])

    def test_structural_diagnosis_is_advisory(self):
        record = compare_netlists(netlist("gold.v:1"), netlist("gate.v:1"), "top")
        self.assertEqual(record["status"], "STRUCTURAL_MATCH_ADVISORY")
        self.assertFalse(record["admission"])

    def test_changes_in_initialization_and_connectivity_do_not_match(self):
        golden = netlist("gold.v")
        candidate = netlist("gate.v")
        candidate["modules"]["top"]["netnames"]["y"]["attributes"]["init"] = "1"
        self.assertEqual(
            compare_netlists(golden, candidate, "top")["status"], "STRUCTURAL_DIFFERENCE"
        )
        candidate = netlist("gate.v")
        candidate["modules"]["top"]["cells"]["r"]["connections"]["D"] = [4]
        self.assertEqual(
            compare_netlists(golden, candidate, "top")["status"], "STRUCTURAL_DIFFERENCE"
        )

    def test_opaque_or_nondeterministic_structure_inconclusive(self):
        opaque = netlist("gate")
        opaque["modules"]["top"]["attributes"]["blackbox"] = "1"
        record = compare_netlists(opaque, opaque, "top")
        self.assertEqual(record["status"], "INCONCLUSIVE")
        self.assertFalse(record["admission"])
        special = netlist("gate")
        special["modules"]["top"]["cells"]["r"]["type"] = "$anyseq"
        self.assertEqual(compare_netlists(special, special, "top")["status"], "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()
