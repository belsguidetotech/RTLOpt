"""Exercise preserved historical RTL against unchanged benchmark contracts."""

import hashlib
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from rtlbaseline.config import load_design
from rtlbaseline.stages.compile import compile_rtl
from rtlbaseline.stages.simulation import simulate_rtl
from rtlbaseline.stages.synthesis import synthesize_generic

INVENTORY = json.loads(Path("research/docs/integration_candidates.json").read_text())["candidates"]
BENCHES = {
    "rtlopt_alu64": ("rtlopt_alu64_tb", "RTLRECIPE_ALU64_PASS"),
    "rtlopt_fsm": ("rtlopt_fsm_tb", "RTLRECIPE_FSM_PASS"),
    "counter_12": ("counter_12_tb", "Your Design Passed"),
}


@pytest.mark.parametrize("entry", INVENTORY, ids=lambda entry: Path(entry["path"]).stem)
def test_preserved_candidate_hash_and_duplicate_provenance(entry):
    assert hashlib.sha256(Path(entry["path"]).read_bytes()).hexdigest() == entry["sha256"]
    if entry["duplicate_of"]:
        assert Path(entry["path"]).read_bytes() == Path(entry["duplicate_of"]).read_bytes()
    assert entry["disposition"] == "preserved_unpromoted"


@pytest.mark.skipif(
    any(shutil.which(tool) is None for tool in ("iverilog", "vvp", "yosys")),
    reason="Requires Icarus Verilog and Yosys",
)
@pytest.mark.parametrize("entry", INVENTORY, ids=lambda entry: Path(entry["path"]).stem)
def test_preserved_candidate_local_gates(entry, tmp_path):
    reference = load_design(entry["manifest"])
    config = replace(reference, rtl_files=(Path(entry["path"]).resolve(),))
    top, marker = BENCHES[config.design_id]
    assert compile_rtl(config, log_dir=tmp_path / "compile")["status"] == "PASS"
    assert (
        simulate_rtl(
            config, testbench_top=top, success_marker=marker, log_dir=tmp_path / "simulation"
        )["status"]
        == "PASS"
    )
    assert synthesize_generic(config, log_dir=tmp_path / "synthesis")["status"] == "PASS"
