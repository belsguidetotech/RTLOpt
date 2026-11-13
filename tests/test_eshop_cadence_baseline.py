"""Local contract tests."""

import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

from rtlbaseline.backends.eshop_cadence_baseline import (
    build_report,
    design_paths,
    inventory,
    prepare_genus,
    run_stage,
    synth_filelist,
)


class EshopBaselineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.example = self.root / "vendor_apb"
        self.example.mkdir()
        self.out = self.root / "results"
        rak, paths = design_paths(self.example)
        for name, path in paths.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("module {}(); endmodule\n".format(name), encoding="utf-8")
        (self.example / "run_lp.f").write_text("-F ${RAK_SOURCE_CODE}/rtl.f\n", encoding="utf-8")

    def test_inventory_distinguishes_dut_from_tc(self):
        result = inventory(self.example)
        self.assertEqual(result["dut_top"], "apb_subsystem_0")
        self.assertEqual(result["testbench_top"], "apb_subsystem_top")
        self.assertTrue(result["files"]["dut"]["sha256"])

    def test_synthesis_filelist_rejects_testbench(self):
        rak, paths = design_paths(self.example)
        listing = self.root / "sources.txt"
        listing.write_text(str(paths["simulation_top"]) + "\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            synth_filelist(listing, self.example)

    def test_prepare_tcl_uses_authorized_library_and_ordered_rtl(self):
        rak, paths = design_paths(self.example)
        listing = self.root / "sources.txt"
        listing.write_text(
            str(paths["gpio_lite"]) + "\n" + str(paths["dut"]) + "\n", encoding="utf-8"
        )
        lib = self.root / "authorized.lib"
        lib.write_text("library(example) {}\n", encoding="utf-8")
        args = types.SimpleNamespace(sources=listing, liberty=[lib], sdc=None)
        with contextlib.redirect_stdout(io.StringIO()):
            prepare_genus(args, self.out, self.example)
        tcl = (self.out / "prepared/genus.tcl").read_text(encoding="utf-8")
        self.assertLess(tcl.index("gpio_lite.v"), tcl.index("apb_subsystem_0.v"))
        self.assertIn("syn_map", tcl)
        self.assertIn(str(lib), tcl)

    def test_stage_summary_zero_errors_is_not_a_false_failure(self):
        script = "print('UVM_ERROR : 0'); print('UVM_FATAL : 0')"
        with contextlib.redirect_stdout(io.StringIO()):
            run_stage("xcelium", [sys.executable, "-c", script], self.out, {}, 10, [])
        stage = json.loads((self.out / "stages/xcelium.json").read_text(encoding="utf-8"))
        self.assertEqual(stage["status"], "tool_completed")
        self.assertEqual(stage["uvm_error_and_fatal_summary"], {"ERROR": 0, "FATAL": 0})
        with contextlib.redirect_stdout(io.StringIO()):
            build_report(self.out, self.example)
        baseline = json.loads((self.out / "baseline_report.json").read_text(encoding="utf-8"))
        self.assertIsNone(baseline["metrics"]["mapped_cell_area_um2"])
        self.assertEqual(baseline["functional_validation"]["formal_equivalence"], "not_run")

    def test_stage_detects_zero_uvm_summary(self):
        script = "print('UVM_ERROR : 0'); print('UVM_FATAL : 0')"
        with contextlib.redirect_stdout(io.StringIO()):
            run_stage("xcelium", [sys.executable, "-c", script], self.out, {}, 10, [])
        stage = json.loads((self.out / "stages/xcelium.json").read_text(encoding="utf-8"))
        self.assertEqual(stage["status"], "tool_completed")
        self.assertEqual(stage["uvm_error_and_fatal_summary"], {"ERROR": 0, "FATAL": 0})
        with contextlib.redirect_stdout(io.StringIO()):
            build_report(self.out, self.example)
        baseline = json.loads((self.out / "baseline_report.json").read_text(encoding="utf-8"))
        self.assertIsNone(baseline["metrics"]["mapped_cell_area_um2"])
        self.assertEqual(baseline["functional_validation"]["formal_equivalence"], "not_run")

    def test_stage_detects_nonzero_uvm_summary(self):
        script = "print('UVM_ERROR : 2'); print('UVM_FATAL : 0')"
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as raised:
            run_stage("xcelium", [sys.executable, "-c", script], self.out, {}, 10, [])
        self.assertEqual(raised.exception.code, 1)
        stage = json.loads((self.out / "stages/xcelium.json").read_text(encoding="utf-8"))
        self.assertEqual(stage["status"], "failed")


if __name__ == "__main__":
    unittest.main()
