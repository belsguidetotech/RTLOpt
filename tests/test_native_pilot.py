"""Regression checks for original RTLLM inputs, without calling a model or EDA."""

import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agents.candidate_validation import validate_bundle_candidate
from rtlbaseline.backends.physical_profiles import get_profile, validate_sdc
from rtlbaseline.config import load_design
from rtlbaseline.native_pilot import LOCK, ROOT, read_lock, validate_pilot
from rtlbaseline.oracle_dependencies import expand_oracle
from rtlbaseline.stages.simulation import simulate_rtl
from scripts.benchmark.native_pilot import identity_commands, validate_all
from scripts.physical.verify_candidate import validate_design_contract


class NativePilotTests(unittest.TestCase):
    def test_all_five_originals_and_physical_contracts(self):
        rows = validate_all()
        self.assertEqual(len(rows), 5)
        for row in rows:
            cfg = load_design(ROOT / row["manifest"])
            contract = validate_design_contract(
                ROOT, manifest_path=row["manifest"], pins_file=row["pins"]
            )
            self.assertEqual(contract["native_pilot_provenance"]["revision"], cfg.source_revision)
            validate_bundle_candidate(cfg, (ROOT / row["identity"]).read_bytes().decode())
            self.assertEqual(cfg.design_id, row["id"])
            self.assertEqual(cfg.rtl_files, (ROOT / row["rtl"],))
            with (ROOT / row["pins"]).open("rb") as stream:
                pins = tomllib.load(stream)
            self.assertEqual(get_profile(pins), row["physical_profile"])
            self.assertEqual(pins["design"]["top_module"], cfg.top_module)
            validate_sdc(
                get_profile(pins),
                ROOT / pins["design"]["constraints"],
                pins["physical"]["clock_period_ns"],
                legacy_untyped="profile" not in pins["physical"],
            )
            if cfg.testbench_dependencies:
                expanded = expand_oracle(
                    cfg.manifest_path.parent, cfg.testbenches[0], cfg.testbench_dependencies
                )
                self.assertIn("original_dut", expanded)
                self.assertIn(row["success_marker"], expanded)
        self.assertEqual(len(identity_commands(rows, "pilot/test")), 5)

    def test_wrong_marker_and_pins_are_rejected(self):
        row = read_lock()["designs"][0]
        manifest = ROOT / row["manifest"]
        with self.assertRaisesRegex(ValueError, "success marker"):
            validate_pilot(manifest, success_marker="Passed")
        with self.assertRaisesRegex(ValueError, "testbench top"):
            validate_pilot(manifest, testbench_top="wrong_top")
        with self.assertRaisesRegex(ValueError, "physical pins"):
            validate_pilot(manifest, pins=ROOT / "configs/toolchains/openroad_orfs.toml")

    def test_original_mutation_is_rejected(self):
        row = read_lock()["designs"][0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name in (LOCK, *row["frozen"]):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            validate_pilot(root / row["manifest"], root=root)
            original_tb = root / row["base"] / "testbench.v"
            original_tb.write_bytes(original_tb.read_bytes() + b"\n// changed\n")
            with self.assertRaisesRegex(ValueError, "Frozen pilot input changed"):
                validate_pilot(root / row["manifest"], root=root)

    def test_native_failure_marker_overrides_success(self):
        row = read_lock()["designs"][0]
        cfg = load_design(ROOT / row["manifest"])
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "fake.log"
            log.write_text(
                "\n--- OUTPUT ---\n"
                + row["success_marker"]
                + "\nError: regression\n--- RESULT ---\n"
            )
            r = Mock(status="PASS", log_file=str(log))
            r.to_dict.return_value = {"status": "PASS"}
            with (
                patch("rtlbaseline.stages.simulation.run_tool", return_value=r),
                patch("rtlbaseline.stages.simulation.get_tool_version", return_value="mock"),
            ):
                result = simulate_rtl(
                    cfg,
                    testbench_top=row["testbench_top"],
                    success_marker=row["success_marker"],
                    failure_markers=(),
                    log_dir=tmp,
                )
            self.assertEqual(result["status"], "FAIL")
            self.assertIn("Error:", result["failure_markers_found"])
            self.assertIsNotNone(result["native_pilot_provenance"])


if __name__ == "__main__":
    unittest.main()
