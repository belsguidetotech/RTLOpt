"""Synthetic schema fixtures, not evaluation evidence."""

import copy
import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.benchmark.closeout import (
    TASK_IDS,
    build_report,
    export,
    included,
    preflight,
    read,
    validate_grades,
)

COHORT = Path(__file__).resolve().parents[1] / "datasets/rtlrecipe_v1/closeout-cohort-20261220.json"


def fixture():
    cohort = {
        "designs": [
            {
                "design_id": "test_design",
                "level": "L1",
                "domain": "Control",
                "campaign_root": "native-test",
                "closeout_admission": "INCLUDED",
                "reported_verdict": "NOT_MEASURED",
            },
            {"design_id": "excluded", "closeout_admission": "NATIVE_FAILED"},
        ],
        "expected_attempts_per_campaign": 3,
    }
    attempts = []
    for idx in range(3):
        tasks = {
            tid: {"status": "NOT_MEASURED", "reason": None, "family": "Test", "task": tid}
            for tid in TASK_IDS
        }
        tasks["T04"]["status"] = "PASS" if idx == 1 else "FAIL"
        tasks["T13"]["status"] = "PARTIAL"
        tasks["T13"]["recorded_cost_usd"] = 0
        attempts.append(
            {
                "candidate_id": str(idx),
                "candidate_sha256": "a" * 64,
                "disposition": "EVALUATED",
                "reason": None,
                "learner_reflected": True,
                "tasks": tasks,
            }
        )
    campaign = {
        "design_id": "test_design",
        "status": "NOT_MEASURED",
        "campaign_status": "COMPLETE",
        "campaign_id": "test-campaign",
        "runtime_revision": "b" * 40,
        "result_sha256": "c" * 64,
        "attempt_budget": 3,
        "attempts_started": 3,
        "attempts": attempts,
        "measured_candidates": 0,
        "independently_promoted": [],
        "task_counts": {tid: {"NOT_MEASURED": 3} for tid in TASK_IDS},
    }
    campaign["task_counts"]["T04"] = {"PASS": 1, "FAIL": 2}
    campaign["task_counts"]["T13"] = {"PARTIAL": 3}
    grades = {
        "schema_version": "rtlrecipe.benchmark.cohort.v1",
        "tasks": [{"id": tid} for tid in TASK_IDS],
        "campaigns": [campaign],
        "rejected": [],
        "design_campaign_counts": {"NOT_MEASURED": 1},
    }
    return cohort, grades


class CloseoutTests(unittest.TestCase):
    def test_frozen_inventory(self):
        cohort = read(COHORT)
        self.assertEqual(len(cohort["designs"]), 49)
        self.assertEqual(len(included(cohort)), 33)
        self.assertEqual(
            sum(row["reported_verdict"] == "IMPROVEMENT" for row in included(cohort).values()),
            2,
        )

    def test_ablation_plan_is_stratified_without_outcome_selection(self):
        cohort = read(COHORT)
        plan = read(COHORT.with_name("ablation-plan-v1.json"))
        self.assertEqual(len(plan["selected_designs"]), 6)
        self.assertEqual(len(plan["jobs"]), 54)
        self.assertEqual(sum(job["attempt_budget"] for job in plan["jobs"]), 162)
        self.assertEqual(len({(j["design_id"], j["arm"], j["seed"]) for j in plan["jobs"]}), 54)
        self.assertEqual(set(plan["arms"]), {"A", "B", "C"})
        for row in plan["selected_designs"]:
            pool = [
                r
                for r in included(cohort).values()
                if (r["level"], r["domain"]) == (row["level"], row["domain"])
            ]

            def rank(r):
                value = plan["selection_salt"] + ":" + r["design_id"]
                return hashlib.sha256(value.encode()).hexdigest()

            self.assertEqual(row["design_id"], min(pool, key=rank)["design_id"])

    def test_preflight_binds_actual_local_result(self):
        cohort, grades = fixture()
        with tempfile.TemporaryDirectory() as directory:
            active = Path(directory)
            metadata = {"source": "fixture", "native_stages": {"compilation": "PASS"}}
            for row in cohort["designs"]:
                row.update(metadata, registry_admission="FIXTURE")
                row.setdefault("level", "L1")
                row.setdefault("domain", "Control")
            registry = {
                "designs": [
                    {
                        "id": row["design_id"],
                        "admission": "FIXTURE",
                        **metadata,
                        "level": row["level"],
                        "domain": row["domain"],
                    }
                    for row in cohort["designs"]
                ]
            }
            lock = active / "lock.json"
            lock.write_text(json.dumps(registry))
            cohort.update(
                source_lock="lock.json",
                source_lock_sha256=hashlib.sha256(lock.read_bytes()).hexdigest(),
                cohort_roots=["native-test"],
            )
            result = active / "experiments/native-test/test_design/test-campaign/result.json"
            result.parent.mkdir(parents=True)
            result.write_text(json.dumps(grades["campaigns"][0]))
            _, bound = preflight(cohort, active)
            self.assertEqual(
                bound["test_design"]["result_sha256"],
                hashlib.sha256(result.read_bytes()).hexdigest(),
            )
            grades["campaigns"][0]["status"] = "NO_GAIN"
            result.write_text(json.dumps(grades["campaigns"][0]))
            with self.assertRaises(ValueError):
                preflight(cohort, active)

    def test_no_empty_csv_and_real_zero(self):
        cohort, grades = fixture()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            grade_path = path / "grades.json"
            grade_path.write_text(json.dumps(grades))
            summary = export(cohort, grades, path / "reports", None, grade_path)
            self.assertEqual(summary["task_records"], 42)
            self.assertEqual(summary["task_record_coverage"]["percent"], 100.0)
            self.assertEqual(summary["improvement_rate_measured"]["percent"], "NOT_APPLICABLE")
            self.assertEqual(summary["task_status_counts"]["T12"], {"NOT_MEASURED": 3})
            for file in (path / "reports").glob("*.csv"):
                with file.open() as handle:
                    for row in csv.DictReader(handle):
                        self.assertTrue(all(v not in ("", None) for v in row.values()), file.name)
            with (path / "reports" / "attempt_summary.csv").open() as handle:
                self.assertEqual(next(csv.DictReader(handle))["recorded_cost_usd"], "0")

    def test_reject_missing_duplicate_and_changed_receipts(self):
        cohort, grades = fixture()
        for mutation in (
            lambda g: g["campaigns"].clear(),
            lambda g: g["campaigns"].append(copy.deepcopy(g["campaigns"][0])),
            lambda g: g["campaigns"][0].update(status="NO_GAIN"),
            lambda g: g["campaigns"][0]["attempts"][0]["tasks"].pop("T05"),
            lambda g: g["campaigns"][0]["attempts"][0]["tasks"]["T05"].update(status=""),
            lambda g: g["campaigns"][0]["task_counts"]["T05"].update(NOT_MEASURED=2),
            lambda g: g["rejected"].append({"reason": "fixture"}),
        ):
            altered = copy.deepcopy(grades)
            mutation(altered)
            with self.assertRaises(ValueError):
                validate_grades(cohort, altered)

    def test_result_binding(self):
        cohort, grades = fixture()
        with self.assertRaises(ValueError):
            validate_grades(
                cohort,
                grades,
                {"test_design": {"campaign_id": "test-campaign", "result_sha256": "wrong"}},
            )

    def test_transitions_descriptive_and_in_order(self):
        cohort, grades = fixture()
        summary, *_, transitions = build_report(cohort, grades)
        self.assertEqual(summary["completed_campaigns"], 1)
        self.assertEqual(
            [(r["from_status"], r["to_status"]) for r in transitions if r["task_id"] == "T04"],
            [("FAIL", "PASS"), ("PASS", "FAIL")],
        )


if __name__ == "__main__":
    unittest.main()
