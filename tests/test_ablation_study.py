"""Offline study collection tests: synthetic receipts are not experiment evidence."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents.ablation_control import ARMS, trial_path
from scripts.benchmark.ablation import collect, identity_receipt, qualification_checks


class StudyTests(unittest.TestCase):
    def test_identity_receipt_binds_original_and_report_digest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "gold.v").write_bytes(b"original")
            (root / "identity.v").write_bytes(b"original")
            row = {"id": "example", "rtl": "gold.v", "identity": "identity.v"}
            directory = root / "identity"
            receipt = directory / "example" / "ppa_results.json"
            receipt.parent.mkdir(parents=True)
            receipt.write_bytes(b"worker result")
            digest = hashlib.sha256(b"original").hexdigest()
            result = {
                "run_id": "123",
                "candidate_rtl_sha256": digest,
                "golden_rtl_sha256": digest,
            }
            with (
                patch("scripts.benchmark.ablation.ROOT", root),
                patch(
                    "scripts.benchmark.native_expansion.validate_identity_report",
                    return_value=result,
                ) as validate,
            ):
                first = identity_receipt(directory, row, "revision")
                validate.assert_called_once_with(row, directory, "revision", root=root)
                self.assertEqual(first["sha256"], hashlib.sha256(b"worker result").hexdigest())
                receipt.write_bytes(b"modified worker result")
                self.assertNotEqual(first, identity_receipt(directory, row, "revision"))
                result["candidate_rtl_sha256"] = "bad"
                with self.assertRaisesRegex(ValueError, "Worker did not measure"):
                    identity_receipt(directory, row, "revision")
                (root / "identity.v").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "not the original RTL"):
                    identity_receipt(directory, row, "revision")

    def test_outcome_independent_qualification(self):
        study = {
            "pilot": True,
            "identity_qualification": {"status": "WORKER_IDENTITY_PASS"},
        }

        def job(arm, measured):
            return {
                "arm": arm,
                "attempt_budget": 3,
                "attempts_started": 3,
                "status": "COMPLETE",
                "verdict": "NOT_MEASURED" if not measured else "NO_GAIN",
                "dispatch_confirmed": True,
                "physical_measured": measured,
                "physical_admission_counts": {
                    "NOT_ADMITTED": 3 - measured,
                    "MEASURED": measured,
                    "UNAVAILABLE": 0,
                },
            }

        # Historical pattern A=3, B=0, C=1 and all-zero are both valid
        # if the actual identity and independent control audits pass.
        rows = [job("A", 3), job("B", 0), job("C", 1)]
        self.assertTrue(all(qualification_checks(study, rows).values()))
        zeros = [job(arm, 0) for arm in ARMS]
        self.assertTrue(all(qualification_checks(study, zeros).values()))

        for bad in (
            {"status": "REJECTED"},
            {"status": "INCOMPLETE"},
            {"attempts_started": 2},
            {"dispatch_confirmed": False},
            {"physical_admission_counts": None},
            {"physical_admission_counts": {"NOT_ADMITTED": 2, "MEASURED": 0, "UNAVAILABLE": 1}},
            {"physical_admission_counts": {"NOT_ADMITTED": 2, "MEASURED": 1, "UNAVAILABLE": 0}},
            {"physical_admission_counts": {"NOT_ADMITTED": 2, "MEASURED": 0, "UNAVAILABLE": 0}},
        ):
            with self.subTest(bad=bad):
                damaged = [rows[0], {**rows[1], **bad}, rows[2]]
                self.assertFalse(all(qualification_checks(study, damaged).values()))
        self.assertFalse(all(qualification_checks(study, rows[:2]).values()))
        self.assertFalse(all(qualification_checks({"pilot": True}, zeros).values()))
        self.assertFalse(all(qualification_checks({**study, "pilot": False}, zeros).values()))

    def test_collect_qualifies_audited_zero_measurement_arm(self):
        jobs = [
            {"design_id": "example", "seed": 11, "arm": arm, "attempt_budget": 3} for arm in ARMS
        ]
        resource = {
            "recorded_inference_calls": 0,
            "recorded_total_tokens": None,
            "recorded_cost_usd": None,
            "recorded_latency_seconds": None,
        }
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            study_path = root / "study.json"
            study_path.write_text("{}")
            grades = []
            for job, measured in zip(jobs, (3, 0, 1)):
                result = trial_path(root, job) / "ablation_result.json"
                result.parent.mkdir(parents=True)
                result.write_text("{}")
                dispatch = root / "dispatch" / f"{result.parent.name}.json"
                dispatch.parent.mkdir(exist_ok=True)
                dispatch.write_text(json.dumps({"job": job, "returncode": 0}))
                grades.append(
                    {
                        "campaign_status": "COMPLETE",
                        "status": "NO_GAIN" if measured else "NOT_MEASURED",
                        "attempts_started": 3,
                        "task_counts": {"T06": {"PROVED": measured}},
                        "measured_candidates": measured,
                        "physical_admission_counts": {
                            "NOT_ADMITTED": 3 - measured,
                            "MEASURED": measured,
                            "UNAVAILABLE": 0,
                        },
                        "result_sha256": "a" * 64,
                        "resource_totals": {"designer": resource, "learner": resource},
                        "inference_routes": {},
                        "attempts": [],
                    }
                )
            study = {
                "pilot": True,
                "jobs": jobs,
                "sampling_mode": "seeded",
                "identity_qualification": {"status": "WORKER_IDENTITY_PASS"},
            }
            with (
                patch("scripts.benchmark.ablation.read_study", return_value=(study, {})),
                patch("scripts.benchmark.grade.audit", side_effect=grades),
            ):
                report = collect(study_path)
            self.assertTrue(report["qualifies"])
            self.assertEqual(report["groups"]["B"]["physical_measured"], 0)
            self.assertEqual(report["groups"]["B"]["complete_verdicts"], {"NOT_MEASURED": 1})

    def test_missing_and_rejected_jobs_stay_in_denominator(self):
        jobs = [
            {"design_id": "example", "seed": 11, "arm": arm, "attempt_budget": 3} for arm in ARMS
        ]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            study_path = root / "study.json"
            study_path.write_text("{}")
            for job in jobs[:2]:
                result = trial_path(root, job) / "ablation_result.json"
                result.parent.mkdir(parents=True)
                result.write_text("{}")
            resource = {
                "recorded_inference_calls": 0,
                "recorded_total_tokens": None,
                "recorded_cost_usd": None,
                "recorded_latency_seconds": None,
            }
            good = {
                "campaign_status": "COMPLETE",
                "status": "IMPROVEMENT",
                "attempts_started": 3,
                "task_counts": {"T06": {"PROVED": 1}},
                "measured_candidates": 1,
                "physical_admission_counts": {"NOT_ADMITTED": 2, "MEASURED": 1, "UNAVAILABLE": 0},
                "result_sha256": "a" * 64,
                "resource_totals": {"designer": resource, "learner": resource},
                "inference_routes": {},
                "attempts": [],
            }
            with (
                patch(
                    "scripts.benchmark.ablation.read_study",
                    return_value=({"pilot": True, "jobs": jobs, "sampling_mode": "unseeded"}, {}),
                ),
                patch(
                    "scripts.benchmark.grade.audit", side_effect=[good, ValueError("bad receipt")]
                ),
            ):
                report = collect(study_path)
            self.assertEqual(report["scheduled"], 3)
            self.assertEqual(report["sampling_mode"], "unseeded")
            self.assertEqual(report["groups"]["A"]["improvement_rate_all"], 1.0)
            self.assertEqual(report["groups"]["B"]["statuses"], {"REJECTED": 1})
            self.assertEqual(report["groups"]["C"]["statuses"], {"NOT_RUN": 1})
            self.assertFalse(report["qualifies"])
            self.assertIsNone(report["pairs"][0]["complete_improvement_delta_B_minus_A"])


if __name__ == "__main__":
    unittest.main()
