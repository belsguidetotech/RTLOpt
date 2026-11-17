"""Frozen ALU-64 benchmark provenance and design-contract tests."""

import hashlib
import tomllib
from pathlib import Path

from rtlbaseline.config import load_design
from scripts.physical.verify_candidate import validate_design_contract

RTL_SHA256 = "ebeb308e82a39e2c12b45a87466638240f0a079f1d0e3ee2bf38c55e687a09f6"
MANIFEST = Path("benchmarks/open_source/rtlopt/alu_64bit/design.toml")
PINS = Path("configs/toolchains/rtlopt_alu64_orfs.toml")


def test_alu64_manifest_and_frozen_source():
    config = load_design(MANIFEST)
    assert config.design_id == "rtlopt_alu64"
    assert config.top_module == "alu_64bit"
    assert len(config.rtl_files) == len(config.testbenches) == 1
    assert config.source_revision == "25e4bbe052f02fde7f34eb8c3e37a7656e7dce20"
    assert hashlib.sha256(config.rtl_files[0].read_bytes()).hexdigest() == RTL_SHA256
    assert config.specification.is_file()


def test_alu64_pins_match_frozen_source():
    contract = validate_design_contract(Path.cwd(), manifest_path=MANIFEST, pins_file=PINS)
    assert contract["golden_sha256"] == RTL_SHA256
    assert contract["top_module"] == "alu_64bit"
    with PINS.open("rb") as stream:
        pins = tomllib.load(stream)
    assert pins["physical"]["clock_period_ns"] == 40.0
    assert pins["design"]["top_module"] == contract["top_module"]


def test_alu64_virtual_clock_is_only_in_physical_sdc():
    rtl = (Path("benchmarks/open_source/rtlopt/alu_64bit") / "alu_64bit.v").read_text()
    sdc = Path("physical/openroad/rtlopt_alu64/constraint.sdc").read_text()
    assert "posedge" not in rtl
    assert "create_clock -name virtual_alu_io" in sdc
    assert "get_ports clk" not in sdc
