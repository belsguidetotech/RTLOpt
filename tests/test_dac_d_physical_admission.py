"""No-spend checks for Experiment D's golden and candidate admission gates."""

import copy
import json
import tomllib
from pathlib import Path
from unittest.mock import patch

import pytest
from test_orfs_pair import _setup

from research.dac_baseline_validation import BENCHES, validate_baseline
from rtlbaseline.backends.base import sha256_file
from rtlbaseline.backends.orfs_pair import compare_pair, prepare_pair
from rtlbaseline.config import load_design
from rtlbaseline.reports import build_baseline_report
from scripts.physical.verify_candidate import validate_design_contract, verify_candidate

ROOT = Path(__file__).resolve().parents[1]
PLAN = tomllib.loads(
    (ROOT / "configs/experiments/dac_sonnet_glm_generalization_v2.toml").read_text()
)


def baseline_fixture(design):
    config = load_design(ROOT / design["manifest"])
    stage = {
        "status": "PASS",
        "top_module": config.top_module,
        "rtl_files": [{"sha256": sha256_file(path)} for path in config.rtl_files],
    }
    return build_baseline_report(
        config,
        compilation=copy.deepcopy(stage),
        synthesis=copy.deepcopy(stage),
        simulation={
            "status": "PASS",
            "success_marker_found": True,
            "failure_markers_found": [],
            "testbench": {
                "top_module": BENCHES[design["id"]][0],
                "sha256": sha256_file(config.testbenches[0]),
            },
        },
    )


@pytest.mark.parametrize("design", PLAN["benchmarks"], ids=lambda d: d["id"])
def test_four_design_reference_and_physical_contracts(tmp_path, design):
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(baseline_fixture(design)))
    receipt = validate_baseline(ROOT, design, path, sha256_file(path))
    assert receipt["local_gates"] == "PASS"
    assert receipt["reported_physical_status"] == "NOT_MEASURED"
    assert receipt["baseline_physical_metrics_admitted"] is False
    assert len(receipt["contract"]["config_sha256"]) == 64
    assert len(receipt["contract"]["sdc_sha256"]) == 64


@pytest.mark.parametrize(
    "mutation",
    ["missing_identity", "wrong_rtl", "wrong_tb", "failed_synthesis", "no_marker"],
)
def test_authorized_hash_alone_does_not_admit_bad_baseline(tmp_path, mutation):
    design = PLAN["benchmarks"][0]
    report = baseline_fixture(design)
    if mutation == "missing_identity":
        report["design"].pop("id")
    elif mutation == "wrong_rtl":
        report["design"]["rtl_files"][0]["sha256"] = "0" * 64
    elif mutation == "wrong_tb":
        report["functional_validation"]["testbench_result"]["testbench"]["sha256"] = "0" * 64
    elif mutation == "failed_synthesis":
        report["generic_synthesis"]["status"] = "TIMEOUT"
    else:
        report["functional_validation"]["testbench_result"]["success_marker_found"] = False
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError):
        validate_baseline(ROOT, design, path, sha256_file(path))


@pytest.mark.parametrize("failed_gate", ["compile", "simulation", "formal", "synthesis"])
def test_candidate_stages_fail_closed_in_cost_order(tmp_path, failed_gate):
    design = PLAN["benchmarks"][1]
    contract = validate_design_contract(
        ROOT, manifest_path=design["manifest"], pins_file=design["physical_profile"]
    )
    names = ["compile", "simulation", "formal", "synthesis"]
    targets = ["compile_rtl", "simulate_rtl", "check_equivalence", "synthesize_generic"]
    from contextlib import ExitStack

    with ExitStack() as stack:
        mocks = [
            stack.enter_context(
                patch(
                    "scripts.physical.verify_candidate." + target,
                    return_value={"status": "TIMEOUT" if gate == failed_gate else "PASS"},
                )
            )
            for gate, target in zip(names, targets, strict=True)
        ]
        result = verify_candidate(
            repo_root=ROOT,
            candidate=contract["golden_path"],
            manifest_path=design["manifest"],
            pins_file=design["physical_profile"],
            output_dir=tmp_path / "gates",
            testbench_top=BENCHES[design["id"]][0],
            success_marker=BENCHES[design["id"]][1],
        )
    assert result["status"] == "FAIL"
    for index, mock in enumerate(mocks):
        assert mock.called == (index <= names.index(failed_gate))


def test_design_marker_cannot_be_replaced_with_empty_success(tmp_path):
    design = PLAN["benchmarks"][0]
    with pytest.raises(ValueError, match="success marker"):
        verify_candidate(
            repo_root=ROOT,
            candidate="benchmarks/open_source/rtllm/counter_12/verified_counter_12.v",
            manifest_path=design["manifest"],
            pins_file=design["physical_profile"],
            output_dir=tmp_path / "gates",
            testbench_top="counter_12_tb",
            success_marker="",
        )


def test_new_design_cannot_downgrade_to_legacy_verification_receipt(tmp_path):
    repo, flow, _, verification, _ = _setup(tmp_path)
    pins = repo / "configs/toolchains/openroad_orfs.toml"
    pins.write_text(pins.read_text().replace('id = "counter_12"', 'id = "rtlopt_fsm"'))
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        with pytest.raises(ValueError, match="version 1.1"):
            prepare_pair(
                repo_root=repo,
                flow_dir=flow,
                candidate="candidates/optimized.v",
                verification_path=verification,
                output_path=tmp_path / "inputs.json",
            )


def test_staged_physical_configuration_cannot_change_after_prepare(tmp_path):
    repo, flow, _, verification, _ = _setup(tmp_path)
    manifest = tmp_path / "inputs.json"
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        prepare_pair(
            repo_root=repo,
            flow_dir=flow,
            candidate="candidates/optimized.v",
            verification_path=verification,
            output_path=manifest,
        )
        staged_sdc = flow / "designs/sky130hd/counter_12/constraint.sdc"
        staged_sdc.write_text("create_clock -period 100 [get_ports clk]\n")
        with pytest.raises(ValueError, match="configuration or RTL changed"):
            compare_pair(
                repo_root=repo,
                flow_dir=flow,
                manifest_path=manifest,
                verification_path=verification,
                output_path=tmp_path / "comparison.json",
            )
