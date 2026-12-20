"""Synthetic unit fixtures only; not evaluation RTL or an oracle."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_benchmark_grade import evaluation, grade, worker

from scripts.benchmark.measurements import MeasurementPass, freeze, line_coverage, lint_counts
from scripts.physical.ppa_report import (
    PHYSICAL_CHECK_COUNTS,
    compact_physical_checks,
    validate_physical_checks,
)


def physical_checks():
    row = {
        **dict.fromkeys(PHYSICAL_CHECK_COUNTS, 0),
        "implementation_equivalence": "PASS",
        "synthesis_cell_area_um2": 10.0,
        "synthesis_cell_count": 4,
        **dict.fromkeys(
            ("synthesis_sha256", "routing_metrics_sha256", "final_metrics_sha256"), "a" * 64
        ),
    }
    return {"baseline": dict(row), "candidate": dict(row, synthesis_cell_area_um2=8.0)}


class SupplementalTests(unittest.TestCase):
    def test_lint_diagnostic_counts(self):
        self.assertEqual(
            lint_counts("%Warning-WIDTH: x\n%Warning-WIDTH: y\nother text\n%Error: x\n"),
            {"Warning:WIDTH": 2, "Error:UNCLASSIFIED": 1},
        )

    def test_coverage_distinguishes_dut_and_testbench(self):
        with tempfile.TemporaryDirectory() as directory:
            cwd = Path(directory)
            info = "SF:dut.v\nDA:1,0\nDA:2,1\nDA:2,3\nend_of_record\n"
            info += "SF:tb.v\nDA:7,2\nend_of_record\n"
            result = line_coverage(info, [cwd / "dut.v"], cwd)
            self.assertEqual(result["instrumented_dut_lines"], 2)
            self.assertEqual(result["hit_dut_lines"], 1)
            self.assertEqual(result["line_coverage_pct"], 50)
            self.assertIsNone(line_coverage(info, [cwd / "missing.v"], cwd))

    def test_policy_freeze_is_non_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pins.json"
            with patch("scripts.benchmark.measurements.tool_identity", return_value=None):
                policy = freeze(path, None)
                self.assertIsNone(policy["tools"]["verilator"])
                with self.assertRaises(FileExistsError):
                    freeze(path, None)

    def test_supplement_never_writes_to_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "repo"
            repo.mkdir()
            with patch("scripts.benchmark.measurements.tool_identity", return_value=None):
                freeze(root / "pins.json", None)
                with self.assertRaisesRegex(ValueError, "disjoint"):
                    MeasurementPass(root / "pins.json", repo / "experiments", repo)
                self.assertFalse((repo / "experiments").exists())

    def test_changed_tool_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "repo"
            repo.mkdir()
            orig = {"version": "v1", "executable_sha256": "a" * 64}
            with patch("scripts.benchmark.measurements.tool_identity", return_value=orig):
                freeze(root / "pins.json", None)
                measure = MeasurementPass(root / "pins.json", root / "out", repo)
                self.assertTrue(measure.check_tool("verilator", root))
            with patch("scripts.benchmark.measurements.tool_identity", return_value=None):
                with self.assertRaisesRegex(ValueError, "identity changed"):
                    measure.check_tool("verilator", root)

    def test_pin_coverage_compiler_and_linker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "repo"
            repo.mkdir()

            def identity(path, cwd):
                return {"path": str(path), "version": "unit", "executable_sha256": "a" * 64}

            with (
                patch("scripts.benchmark.measurements.tool_identity", return_value=None),
                patch("scripts.benchmark.measurements.build_tool_identity", side_effect=identity),
            ):
                freeze(root / "old.json", None)
                old = MeasurementPass(root / "old.json", root / "old-out", repo)
                self.assertIsNone(old.coverage_build_command(root))
                freeze(
                    root / "pins.json",
                    None,
                    cxx=Path("/usr/bin/clang++"),
                    make=Path("/usr/bin/make"),
                )
                measure = MeasurementPass(root / "pins.json", root / "out", repo)
                cmd = measure.coverage_build_command(root)
                self.assertIn("CXX=/usr/bin/clang++", cmd)
                self.assertIn("LINK=/usr/bin/clang++", cmd)
                self.assertIn("MAKE=/usr/bin/make", cmd)
                self.assertIn("MAKEFLAGS", cmd)
            with patch("scripts.benchmark.measurements.build_tool_identity", return_value=None):
                with self.assertRaisesRegex(ValueError, "identity changed"):
                    measure.coverage_build_command(root)

    def test_explicit_paired_worker_checks_enrich_t08_t10_not_t14(self):
        report = worker()
        report["physical_checks"] = physical_checks()
        rows = grade(evaluation(), report)
        self.assertEqual(rows["T08"]["status"], "MEASURED")
        self.assertEqual(rows["T08"]["metric"]["relative_change_pct"], -20)
        self.assertEqual(rows["T10"]["status"], "PASS")
        self.assertFalse(rows["T14"]["promotion_eligible"])
        self.assertEqual(rows["T12"]["status"], "NOT_MEASURED")

    def test_checks_reject_nonzero_count_missing_digest_or_bad_area(self):
        for field, value in (
            ("detailed_route_drc_violations", 1),
            ("setup_violations", False),
            ("routing_metrics_sha256", ""),
            ("synthesis_cell_area_um2", float("nan")),
        ):
            checks = physical_checks()
            checks["candidate"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_physical_checks(checks)

    def test_projection_removes_raw_artifacts(self):
        pair = physical_checks()
        full = {}
        for label, row in pair.items():
            evidence = {
                name: {"path": "/private/not-published", "sha256": row[name + "_sha256"]}
                for name in ("synthesis", "routing_metrics", "final_metrics")
            }
            full[label] = {
                "physical_ppa": {
                    **row,
                    "evidence": evidence,
                    "implementation_equivalence": {"status": "PASS"},
                }
            }
        compact = compact_physical_checks({"physical_evidence": full})
        self.assertEqual(compact, pair)
        self.assertNotIn("/private", str(compact))


if __name__ == "__main__":
    unittest.main()

