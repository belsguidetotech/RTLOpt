"""Toolchain setup tests."""

import os
import platform
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents.toolchain_preflight import (
    ToolchainPreflightError,
    run_preflight,
    save_snapshot,
)


class ToolchainPreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.root = self.directory / "oss-cad-suite"
        (self.root / "bin").mkdir(parents=True)
        (self.root / "VERSION").write_text("20261110\n", encoding="utf-8")
        names = {
            "yosys": "Yosys 0.70+368 (test)",
            "eqy": "EQY v0.70-2-g3301516",
            "iverilog": "Icarus Verilog version 14.0 (test)",
            "vvp": "Icarus Verilog runtime version 14.0 (test)",
            "sby": "SBY v0.70-9-g79fc9ed",
            "z3": "Z3 version 4.15.5 - 64 bit",
        }
        for name, version in names.items():
            tool = self.root / "bin" / name
            tool.write_text(f"#!/bin/sh\nprintf '%s\\n' '{version}'\n", encoding="utf-8")
            tool.chmod(0o755)
        self.config = self.directory / "toolchain.toml"
        self.config.write_text(
            '[toolchain]\nname = "oss_cad_suite"\nbackend = "open_source"\n'
            f'platform = "{sys.platform}-{platform.machine().lower()}"\n'
            'root_env = "RTLOPT_OSS_CAD_ROOT"\nrelease = "20261110"\n'
            '[tools]\ncompiler = "iverilog"\nsimulator = "vvp"\n'
            'formal = "eqy"\nsynthesis = "yosys"\n'
            'formal_driver = "sby"\n'
            'smt_solver = "z3"\n'
            "[versions]\n"
            'yosys = "0.70+368"\n'
            'eqy = "v0.70-2-g3301516"\n'
            'iverilog = "14.0"\n'
            'vvp = "14.0"\n'
            'sby = "v0.70-9-g79fc9ed"\n'
            'z3 = "4.15.5"\n'
            "[verification]\ncompilation = true\n"
            "[ppa]\nphysical_ppa = false\n",
            encoding="utf-8",
        )
        env_patch = patch.dict(os.environ, {"RTLOPT_OSS_CAD_ROOT": str(self.root)})
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_success_prepends_tool_paths_and_captures_versions(self) -> None:
        os.environ["PATH"] += os.pathsep + str(self.root / "bin")
        result = run_preflight(self.config)
        self.assertEqual(result["release"], "20261110")
        self.assertEqual(result["tools"]["eqy"]["version"], "EQY v0.70-2-g3301516")
        self.assertEqual(result["declared_tools"]["formal"], "eqy")
        self.assertEqual(result["ppa_capabilities"]["physical_ppa"], False)
        self.assertEqual(
            os.environ["PATH"].split(os.pathsep)[0], str((self.root / "bin").resolve())
        )
        self.assertEqual(os.environ["PATH"].split(os.pathsep).count(str(self.root / "bin")), 1)

    def test_mismatched_release_rejected(self) -> None:
        (self.root / "VERSION").write_text("20261109\n", encoding="utf-8")
        with self.assertRaisesRegex(ToolchainPreflightError, "release mismatch"):
            run_preflight(self.config)

    def test_missing_tool_rejected(self) -> None:
        (self.root / "bin" / "eqy").unlink()
        with self.assertRaisesRegex(ToolchainPreflightError, "Missing executable"):
            run_preflight(self.config)

    def test_mismatched_tool_version_rejected(self) -> None:
        tool = self.root / "bin" / "yosys"
        tool.write_text("#!/bin/sh\necho 'Yosys 0.69'\n", encoding="utf-8")
        with self.assertRaisesRegex(ToolchainPreflightError, "version mismatch"):
            run_preflight(self.config)

    def test_platform_mismatch_rejected(self) -> None:
        configuration = self.config.read_text(encoding="utf-8")
        actual = f"{sys.platform}-{platform.machine().lower()}"
        self.config.write_text(
            configuration.replace(actual, "unknown-architecture"), encoding="utf-8"
        )
        with self.assertRaisesRegex(ToolchainPreflightError, "Platform mismatch"):
            run_preflight(self.config)

    def test_snapshot_idempotent_but_immutable(self) -> None:
        result = run_preflight(self.config)
        path = self.directory / "campaign.toolchain.json"
        self.assertEqual(save_snapshot(result, path), path.resolve())
        self.assertEqual(save_snapshot(result, path), path.resolve())
        changed = dict(result, release="other")
        with self.assertRaisesRegex(ToolchainPreflightError, "different toolchain"):
            save_snapshot(changed, path)


if __name__ == "__main__":
    unittest.main()
