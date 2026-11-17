"""Offline checks for frozen RTL-OPT MAC onboarding (not EDA proof)."""

import hashlib
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "benchmarks/open_source/rtlopt/mac"


def test_upstream_source_is_exact_pinned_git_blob():
    raw = (BASE / "mac.v").read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    assert blob == "ebc4240101b10812c3a8fd74deb43971d6832be8"


def test_manifest_pins_and_same_source_top():
    with (BASE / "design.toml").open("rb") as f:
        manifest = tomllib.load(f)
    with (ROOT / "configs/toolchains/rtlopt_mac_orfs.toml").open("rb") as f:
        pins = tomllib.load(f)
    assert manifest["design"]["id"] == pins["design"]["id"] == "rtlopt_mac"
    assert manifest["design"]["top_module"] == pins["design"]["top_module"] == "mac"
    source = (BASE / manifest["files"]["rtl"][0]).read_bytes()
    assert hashlib.sha256(source).hexdigest() == pins["design"]["rtl_sha256"]
    assert (ROOT / pins["design"]["config"]).is_file()
    assert (ROOT / pins["design"]["constraints"]).is_file()
    assert pins["physical"]["clock_period_ns"] > 0
    assert manifest["design"]["revision"] == "25e4bbe052f02fde7f34eb8c3e37a7656e7dce20"


def test_testbench_has_independent_signed_pipeline_oracle_and_timeout():
    tb = (BASE / "mac_tb.v").read_text()
    assert "module rtlopt_mac_tb" in tb
    assert "RTLRECIPE_MAC_PASS" in tb
    assert "MAC_MISMATCH" in tb
    assert "!==" in tb
    assert "prev_product <= prev_a * prev_b;" in tb
    assert "prev_acc <= prev_acc + prev_product;" in tb
    assert re.search(r"\$fatal\(1,.*timeout", tb)
    spec = (BASE / "spec.md").read_text()
    assert "mac_ref" in spec and "not" in spec.lower()
    assert "MIT License" in (BASE / "upstream_LICENSE.txt").read_text()
