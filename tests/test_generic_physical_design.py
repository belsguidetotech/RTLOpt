"""No network or EDA: fail-closed contracts for generic physical evaluation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts.physical.orfs_job import inputs_environment, pins_environment
from scripts.physical.verify_candidate import validate_design_contract


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def test_manifest_and_pins_match(tmp_path: Path) -> None:
    design = tmp_path / "benchmarks/open_source/rtlopt/fsm"
    design.mkdir(parents=True)
    (design / "fsm.v").write_bytes(b"module fsm; endmodule\n")
    (design / "fsm_tb.v").write_bytes(b"module tb; endmodule\n")
    (design / "design.toml").write_text("""[design]
id="rtlopt_fsm"
source="RTL-OPT"
source_kind="open_source"
top_module="fsm"
[files]
rtl=["fsm.v"]
testbenches=["fsm_tb.v"]
""")
    physical = tmp_path / "physical/openroad/rtlopt_fsm"
    physical.mkdir(parents=True)
    (physical / "config.mk").write_text("export DESIGN_NAME = fsm\n")
    (physical / "constraint.sdc").write_text("create_clock -period 10 clk\n")
    pins = tmp_path / "configs/toolchains/rtlopt_fsm_orfs.toml"
    pins.parent.mkdir(parents=True)
    pins.write_text(f'''[source]
commit="{"a" * 40}"
[container]
image="openroad/orfs@sha256:{"b" * 64}"
[design]
id="rtlopt_fsm"
top_module="fsm"
rtl="benchmarks/open_source/rtlopt/fsm/fsm.v"
rtl_sha256="{_sha((design / "fsm.v").read_bytes())}"
config="physical/openroad/rtlopt_fsm/config.mk"
constraints="physical/openroad/rtlopt_fsm/constraint.sdc"
[physical]
platform="sky130hd"
flow_variant="base"
clock_period_ns=10.0
''')
    contract = validate_design_contract(
        tmp_path,
        manifest_path="benchmarks/open_source/rtlopt/fsm/design.toml",
        pins_file="configs/toolchains/rtlopt_fsm_orfs.toml",
    )
    assert contract["design_id"] == "rtlopt_fsm"
    assert contract["golden_sha256"] == _sha((design / "fsm.v").read_bytes())
    env = pins_environment(
        tmp_path,
        "benchmarks/open_source/rtlopt/fsm/design.toml",
        "configs/toolchains/rtlopt_fsm_orfs.toml",
    )
    assert env["RTLRECIPE_DESIGN_ID"] == "rtlopt_fsm"
    assert env["ORFS_COMMIT"] == "a" * 40
    (design / "fsm.v").write_text("module fsm; wire tampered; endmodule\n")
    with pytest.raises(ValueError, match="Manifest and physical pins disagree"):
        validate_design_contract(
            tmp_path,
            manifest_path="benchmarks/open_source/rtlopt/fsm/design.toml",
            pins_file="configs/toolchains/rtlopt_fsm_orfs.toml",
        )


def test_input_names_and_dynamic_paths(tmp_path: Path) -> None:
    path = tmp_path / "inputs.json"
    path.write_text(
        json.dumps(
            {
                "status": "PREPARED",
                "platform": "sky130hd",
                "flow_variant": "base",
                "design_nicknames": {
                    "baseline": "rtlopt_fsm_baseline",
                    "candidate": "rtlopt_fsm_candidate",
                },
            }
        )
    )
    result = inputs_environment(path)
    assert result["BASELINE_CONFIG"] == "/work/designs/sky130hd/rtlopt_fsm_baseline/config.mk"
    assert result["CANDIDATE_CONFIG"] == "/work/designs/sky130hd/rtlopt_fsm_candidate/config.mk"
    bad = json.loads(path.read_text())
    bad["design_nicknames"]["candidate"] = "../../bad"
    path.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="Unsafe staged"):
        inputs_environment(path)


def test_generic_workflow_never_uses_counter12_paths() -> None:
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github/workflows/rtlrecipe-candidate-ppa.yml").read_text()
    for text in (
        "counter_12_baseline",
        "counter_12_candidate",
        "counter_12_tb",
        "configs/toolchains/openroad_orfs.toml",
    ):
        assert text not in workflow
    assert '--manifest "$DESIGN_MANIFEST"' in workflow
    assert '--pins "$PHYSICAL_PINS"' in workflow
    assert '--repo-commit "$GITHUB_SHA"' in workflow
