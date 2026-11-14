"""Offline contracts for pinned, formally gated, paired OpenROAD runs."""

import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from rtlbaseline.backends.orfs_pair import compare_pair, prepare_pair
from scripts.physical.verify_candidate import verify_candidate


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _save(path: Path, contents: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")
    return path


def _setup(tmp_path: Path) -> tuple[Path, Path, Path, Path, Path]:
    repo = tmp_path / "repo"
    flow = tmp_path / "orfs" / "flow"
    flow.mkdir(parents=True)
    golden = _save(
        repo / "benchmark/verified_counter_12.v", "module verified_counter_12; endmodule\n"
    )
    candidate = _save(
        repo / "candidates/optimized.v", "module verified_counter_12; wire foo; endmodule\n"
    )
    _save(repo / "physical/config.mk", "export DESIGN_NAME = verified_counter_12\n")
    _save(repo / "physical/constraint.sdc", "create_clock -period 10.0 [get_ports clk]\n")
    liberty = _save(flow / "platforms/sky130hd/lib/cells.lib", "library(cells) {}\n")
    pins = f'''schema_version = "1.0"
[source]
repository = "https://example.test/ORFS"
commit = "{"a" * 40}"
[container]
image = "openroad/orfs@sha256:{"b" * 64}"
[design]
id = "counter_12"
top_module = "verified_counter_12"
rtl = "benchmark/verified_counter_12.v"
rtl_sha256 = "{_hash(golden)}"
config = "physical/config.mk"
constraints = "physical/constraint.sdc"
[physical]
platform = "sky130hd"
flow_variant = "base"
clock_period_ns = 10.0
[technology]
corner = "tt_025C_1v80"
liberty_relative_path = "flow/platforms/sky130hd/lib/cells.lib"
liberty_sha256 = "{_hash(liberty)}"
'''
    _save(repo / "configs/toolchains/openroad_orfs.toml", pins)
    verification = {
        "status": "PASS",
        "golden_sha256": _hash(golden),
        "candidate_sha256": _hash(candidate),
        "stages": {
            s: {"status": "PASS"}
            for s in (
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "generic_synthesis",
            )
        },
    }
    verification_path = _save(tmp_path / "evidence/verification.json", json.dumps(verification))
    return repo, flow, candidate, verification_path, golden


def _physical(area: float) -> dict:
    return {
        "physical_ppa": {
            "status": "PASS",
            "clock_period_ns": 10.0,
            "final_stdcell_area_um2": area,
            "setup_wns_ns": 1.0,
            "hold_wns_ns": 0.2,
            "estimated_fmax_mhz": 200.0,
            "evidence": {"final_metrics": {"path": "/artifact", "sha256": "c" * 64}},
        },
        "power": {"status": "ESTIMATED", "activity_annotated": False, "power_mw": 0.1},
    }


def test_prepare_and_compare_identical_pins(tmp_path: Path) -> None:
    repo, flow, candidate, verification, _golden = _setup(tmp_path)
    manifest = tmp_path / "evidence/manifest.json"
    output = tmp_path / "evidence/comparison.json"
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        prepared = prepare_pair(
            repo_root=repo,
            flow_dir=flow,
            candidate="candidates/optimized.v",
            verification_path=verification,
            output_path=manifest,
        )
        assert prepared["status"] == "PREPARED"
        assert prepared["settings_sha256"] != prepared["candidate_rtl_sha256"]
        assert _hash(flow / "designs/src/counter_12_candidate/verified_counter_12.v") == _hash(
            candidate
        )
        wrapper = (flow / "designs/sky130hd/counter_12_candidate/config.mk").read_text()
        assert "export DESIGN_NICKNAME = counter_12_candidate" in wrapper
        assert "include /work/designs/sky130hd/counter_12/config.mk" in wrapper
        with patch("rtlbaseline.backends.orfs_pair.parse_openroad_artifact") as parse:
            parse.side_effect = [_physical(100), _physical(80)]
            compared = compare_pair(
                repo_root=repo,
                flow_dir=flow,
                manifest_path=manifest,
                verification_path=verification,
                output_path=output,
                run_id="123",
            )
    assert compared["status"] == "PASS"
    area = compared["metrics"]["final_stdcell_area_um2"]
    assert area["relative_change_pct"] == -20
    assert area["absolute_change"] == -20
    assert compared["metrics"]["estimated_power_mw"]["status"] == "COMPARABLE"
    assert compared["energy"]["status"] == "NOT_MEASURED"
    assert compared["verification_sha256"] == _hash(verification)
    assert output.is_file()


def test_preparation_requires_real_proof_gate(tmp_path: Path) -> None:
    repo, flow, _candidate, verification, _golden = _setup(tmp_path)
    record = json.loads(verification.read_text())
    record["stages"]["formal_equivalence"]["status"] = "NOT_PROVEN"
    verification.write_text(json.dumps(record))
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        with pytest.raises(ValueError, match="lacks passing"):
            prepare_pair(
                repo_root=repo,
                flow_dir=flow,
                candidate="candidates/optimized.v",
                verification_path=verification,
                output_path=tmp_path / "evidence/manifest.json",
            )


def test_unverified_candidate_tamper_rejected(tmp_path: Path) -> None:
    repo, flow, candidate, verification, _golden = _setup(tmp_path)
    manifest = tmp_path / "evidence/manifest.json"
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        prepare_pair(
            repo_root=repo,
            flow_dir=flow,
            candidate="candidates/optimized.v",
            verification_path=verification,
            output_path=manifest,
        )
        candidate.write_text("module malicious; endmodule\n")
        with pytest.raises(ValueError, match="changed"):
            compare_pair(
                repo_root=repo,
                flow_dir=flow,
                manifest_path=manifest,
                verification_path=verification,
                output_path=tmp_path / "comparison.json",
            )


def test_failed_physical_implementation_never_claims_improvement(tmp_path: Path) -> None:
    repo, flow, _candidate, verification, _golden = _setup(tmp_path)
    manifest = tmp_path / "evidence/manifest.json"
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        prepare_pair(
            repo_root=repo,
            flow_dir=flow,
            candidate="candidates/optimized.v",
            verification_path=verification,
            output_path=manifest,
        )
        fail = _physical(20)
        fail["physical_ppa"]["status"] = "FAIL"
        with patch("rtlbaseline.backends.orfs_pair.parse_openroad_artifact") as parse:
            parse.side_effect = [_physical(100), fail]
            result = compare_pair(
                repo_root=repo,
                flow_dir=flow,
                manifest_path=manifest,
                verification_path=verification,
                output_path=tmp_path / "comparison.json",
            )
    assert result["status"] == "FAIL"
    assert all(entry["status"] == "NOT_COMPARABLE" for entry in result["metrics"].values())


def test_candidate_path_escape_rejected(tmp_path: Path) -> None:
    repo, flow, _candidate, verification, _golden = _setup(tmp_path)
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        with pytest.raises(ValueError, match="repository-relative"):
            prepare_pair(
                repo_root=repo,
                flow_dir=flow,
                candidate="../outside.v",
                verification_path=verification,
                output_path=tmp_path / "no.json",
            )


def test_existing_verification_file_is_immutable(tmp_path: Path) -> None:
    repo, flow, _candidate, verification, _golden = _setup(tmp_path)
    output = tmp_path / "evidence/verification.json"
    with patch("rtlbaseline.backends.orfs_pair._git_head", return_value="a" * 40):
        prepare_pair(
            repo_root=repo,
            flow_dir=flow,
            candidate="candidates/optimized.v",
            verification_path=verification,
            output_path=tmp_path / "evidence/manifest.json",
        )
        with pytest.raises(FileExistsError):
            prepare_pair(
                repo_root=repo,
                flow_dir=flow,
                candidate="candidates/optimized.v",
                verification_path=output,
                output_path=tmp_path / "evidence/manifest.json",
            )


def test_verify_gate_stops_after_failed_compile(tmp_path: Path) -> None:
    repo, _flow, _candidate, _verification, _golden = _setup(tmp_path)
    _save(
        repo / "benchmark/design.toml",
        '[design]\nid="counter_12"\nsource="RTLLM"\nsource_kind="open_source"\n'
        'top_module="verified_counter_12"\n'
        '[files]\nrtl=["verified_counter_12.v"]\n',
    )
    # verify_candidate is intentionally tied to this benchmark's actual manifest.
    actual = repo / "benchmarks/open_source/rtllm/counter_12/design.toml"
    _save(
        actual,
        (repo / "benchmark/design.toml")
        .read_text()
        .replace('rtl=["verified_counter_12.v"]', 'rtl=["verified_counter_12.v"]'),
    )
    _save(actual.parent / "verified_counter_12.v", "module verified_counter_12; endmodule\n")
    with patch("scripts.physical.verify_candidate.compile_rtl", return_value={"status": "FAIL"}):
        result = verify_candidate(
            repo_root=repo,
            candidate="candidates/optimized.v",
            output_dir=tmp_path / "new-verification",
            testbench_top="counter_12_tb",
            success_marker="Your Design Passed",
        )
    assert result["status"] == "FAIL"
    assert result["stages"]["formal_equivalence"]["status"] == "NOT_RUN"
