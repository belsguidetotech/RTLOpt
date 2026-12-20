"""Offline study collection tests: synthetic receipts are not experiment evidence."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents.ablation_control import ARMS, trial_path
from scripts.benchmark.ablation import collect


class StudyTests(unittest.TestCase):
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
