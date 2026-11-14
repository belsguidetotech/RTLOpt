"""Tests for the pinned counter_12 physical environment."""

import hashlib
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs/toolchains/openroad_orfs.toml"


@pytest.fixture(scope="module")
def config():
    with CONFIG_PATH.open("rb") as handle:
        return tomllib.load(handle)


def test_openroad_commit_is_pinned(config):
    commit = config["source"]["commit"]

    assert re.fullmatch(r"[0-9a-f]{40}", commit)
    assert commit == ("64939f3717ad7c694199ba04cb98924b98022868")


def test_container_uses_immutable_digest(config):
    image = config["container"]["image"]

    assert re.fullmatch(
        r"openroad/orfs@sha256:[0-9a-f]{64}",
        image,
    )


def test_golden_rtl_hash(config):
    design = config["design"]

    rtl_path = ROOT / design["rtl"]

    assert rtl_path.is_file()

    actual_hash = hashlib.sha256(rtl_path.read_bytes()).hexdigest()

    assert actual_hash == design["rtl_sha256"]


def test_physical_input_files_exist(config):
    design = config["design"]

    assert (ROOT / design["config"]).is_file()
    assert (ROOT / design["constraints"]).is_file()


def test_design_settings(config):
    design = config["design"]
    physical = config["physical"]

    assert design["id"] == "counter_12"
    assert design["top_module"] == "verified_counter_12"

    assert physical["platform"] == "sky130hd"
    assert physical["flow_variant"] == "base"
    assert physical["clock_period_ns"] == 10.0


def test_liberty_hash_is_pinned(config):
    technology = config["technology"]

    assert technology["corner"] == "tt_025C_1v80"
    assert re.fullmatch(
        r"[0-9a-f]{64}",
        technology["liberty_sha256"],
    )


def test_historical_run_is_recorded(config):
    baseline = config["historical_baseline"]

    assert baseline["github_actions_run_id"] == ("40584850914")
    assert re.fullmatch(
        r"[0-9a-f]{40}",
        baseline["rtlopt_commit"],
    )
