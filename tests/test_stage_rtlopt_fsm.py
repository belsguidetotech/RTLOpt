"""Reviewable FSM staging inputs and immutable reference pins."""

import tomllib

import pytest

from research.stage_rtlopt_fsm import (
    ORFS_IMAGE,
    ORFS_REVISION,
    SKY130_LIB_SHA256,
    StageError,
    make_pins,
)


def valid_counter12():
    return {
        "source": {"commit": ORFS_REVISION},
        "container": {"image": ORFS_IMAGE},
        "technology": {
            "corner": "tt_025C_1v80",
            "liberty_relative_path": "flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib",
            "liberty_sha256": SKY130_LIB_SHA256,
        },
        "physical": {"platform": "sky130hd"},
    }


def test_fsm_pins_reuse_only_reviewed_orfs_environment():
    pins = tomllib.loads(make_pins(valid_counter12(), "d" * 64))
    assert pins["design"]["id"] == "rtlopt_fsm"
    assert pins["design"]["top_module"] == "fsm"
    assert pins["design"]["rtl_sha256"] == "d" * 64
    assert pins["source"]["commit"] == ORFS_REVISION
    assert pins["container"]["image"] == ORFS_IMAGE


def test_fsm_staging_refuses_different_orfs_revision():
    env = valid_counter12()
    env["source"]["commit"] = "e" * 40
    with pytest.raises(StageError, match="validated ORFS technology pins differ"):
        make_pins(env, "d" * 64)
