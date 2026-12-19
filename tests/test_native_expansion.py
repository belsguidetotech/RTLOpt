"""Source-lock, stage admission and exact oracle regressions; no EDA or LLM."""

import tempfile
import tomllib
import unittest
from pathlib import Path

from rtlbaseline.native_expansion import (
    ROOT,
    digest,
    native_case_count_ok,
    read_expansion,
    validate_row,
)
from scripts.benchmark.native_expansion import inspect_receipt, select


class ExpansionTests(unittest.TestCase):
    def setUp(self):
        self.rows = read_expansion()["designs"]

    def test_counts_and_fail_closed_admission(self):
        self.assertEqual(len(self.rows), 49)
        self.assertEqual(len({r["id"] for r in self.rows}), 49)
        self.assertEqual(sum(r["native_status"] == "BASELINE_NATIVE_PASS" for r in self.rows), 42)
        self.assertEqual(len(select(self.rows, [], None)), 33)
        self.assertEqual(len(select(self.rows, [], None, True)), 38)
        self.assertEqual(sum(r["admission"] == "HELD_PHYSICAL_CONTRACT" for r in self.rows), 4)
        self.assertEqual(sum(r["admission"] == "NATIVE_FAILED" for r in self.rows), 7)
        for name in ("freq_div", "square_wave", "float_multi", "secworks_uart"):
            with self.assertRaises(ValueError):
                select(self.rows, [name], None)

    def test_scenarios_pin_complete_source_inventory(self):
        for row in select(self.rows, [], None):
            pins = tomllib.loads(row["generated"][row["pins"]])
            self.assertEqual(pins["design"]["id"], row["id"])
            self.assertEqual(pins["design"]["rtl_sha256"], row["frozen"][row["rtl"]])
            self.assertEqual(row["frozen"][row["rtl"]], row["frozen"][row["identity"]])
            self.assertEqual(pins["physical"]["profile"], row["physical_profile"])
            sdc = row["generated"][pins["design"]["constraints"]]
            self.assertEqual(sdc.count("create_clock "), 1)
            self.assertNotIn("set_false_path", sdc)
            self.assertNotIn("set_clock_groups", sdc)
            for name, content in row["generated"].items():
                self.assertEqual(digest(content.encode()), row["frozen"][name])
            manifest = tomllib.loads(row["generated"][row["manifest"]])
            self.assertEqual(manifest["files"]["rtl"], row["rtl_files"])
            self.assertEqual(manifest["files"]["testbenches"], row["testbenches"])
            if row["source"].startswith("secworks/"):
                self.assertEqual(pins["design"]["bundle_manifest"], row["manifest"])
                for name in (*row["rtl_files"], *row["testbenches"]):
                    self.assertEqual(
                        manifest["bundle"]["input_sha256"][name], row["copy_files"][name]
                    )

    def test_native_exact_case_counts(self):
        self.assertTrue(native_case_count_ok("*** All 20 test cases completed successfully.", 20))
        self.assertFalse(native_case_count_ok("*** All 5 test cases completed successfully.", 20))
        self.assertFalse(
            native_case_count_ok(
                "*** All 20 test cases completed successfully.\n*** All 20 test cases completed successfully.",
                20,
            )
        )
        self.assertTrue(native_case_count_ok("", None))

    def test_frozen_file_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root / "gold.v"
            source.write_bytes(b"gold")
            row = {"frozen": {"gold.v": digest(b"gold")}, "originals": {}}
            validate_row(root, row)
            source.write_bytes(b"different")
            with self.assertRaisesRegex(ValueError, "Frozen"):
                validate_row(root, row)

    def test_missing_receipt_is_not_pass(self):
        row = select(self.rows, ["adder_32bit"], None)[0]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp).resolve()
            with self.assertRaises((KeyError, ValueError, FileNotFoundError)):
                inspect_receipt(row, directory, {"id": row["id"], "status": "BASELINE_NATIVE_PASS"})

    def test_runtime_vectors_are_pinned(self):
        rows = [r for r in self.rows if r.get("runtime_data")]
        self.assertEqual(
            {r["design"] for r in rows}, {"alu", "calendar", "signal_generator", "multi_booth_8bit"}
        )
        for row in rows:
            for name, sha in row["runtime_data"].items():
                self.assertEqual(sha, row["copy_files"][name])
                self.assertEqual(sha, row["originals"][name]["sha256"])

    def test_actual_stage_when_present(self):
        # Source copies are deliberately staged from the user's receipts, not this patch.
        # If present, validate exact frozen bytes (including original test vectors).
        for row in self.rows:
            if row["cohort"] != "original-pilot" and (ROOT / row["base"]).exists():
                validate_row(ROOT, row)


if __name__ == "__main__":
    unittest.main()
