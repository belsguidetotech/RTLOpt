import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = "wideexpr_00701"


def test_baseline_compiles():
    result = subprocess.run(
        ["iverilog", "-g2012", "-s", TOP, "-t", "null", "baseline.v"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_baseline_synthesizes():
    script = f"read_verilog baseline.v; hierarchy -check -top {TOP}; synth -top {TOP}; stat"
    result = subprocess.run(
        ["yosys", "-Q", "-p", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
