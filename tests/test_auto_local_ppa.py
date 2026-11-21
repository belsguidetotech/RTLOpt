"""Pure discovery/staging tests; no Slurm, LLM, OpenROAD or GitHub needed."""

import hashlib
import json
from pathlib import Path

import pytest

from scripts.physical import auto_local_ppa as ppa


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setattr(ppa, "REPO", repo)
    (repo / "benchmarks").mkdir()
    (repo / "benchmarks" / "test.toml").write_text("manifest", encoding="utf-8")
    (repo / "configs" / "toolchains").mkdir(parents=True)
    (repo / "configs" / "toolchains" / "test.toml").write_text("pins", encoding="utf-8")
    (repo / "physical").mkdir()
    (repo / "physical" / "config.mk").write_text("export DESIGN_NAME = dut\n")
    (repo / "physical" / "constraint.sdc").write_text("create_clock -period 10 clk\n")
    (repo / "physical" / "golden.v").write_text("module dut; endmodule\n")
    root = repo / "experiments" / "run001"
    attempt = root / "trials" / "example" / "my-model" / "seed-11" / "abcdef123456"
    evidence = attempt / "evaluations" / "abcdef123456-eval" / "evaluation.json"
    evidence.parent.mkdir(parents=True)
    candidate = attempt / "candidate.v"
    candidate.write_text("module dut; wire a; endmodule\n")
    data = {
        "candidate_id": "abcdef123456",
        "overall_status": "VERIFIED",
        "formal_equivalence": {"status": "PROVED"},
        "stages": {key: {"status": "PASS"} for key in ppa.GATES},
        "request": {
            "candidate": {
                "rtl_files": [
                    {
                        "path": str(candidate),
                        "sha256": _sha(candidate),
                    }
                ]
            }
        },
    }
    evidence.write_text(json.dumps(data))
    plan = {
        "designs": [
            {
                "id": "example",
                "manifest": "benchmarks/test.toml",
                "physical_pins": "configs/toolchains/test.toml",
                "testbench_top": "tb",
                "success_marker": "PASS",
            }
        ]
    }
    return repo, root, evidence, data, plan


def test_scan_all_verified_even_without_generic_improvement(tmp_path, monkeypatch):
    _, root, _, _, plan = _fixture(tmp_path, monkeypatch)
    found = ppa.scan(root, plan)
    assert len(found) == 1
    assert found[0].candidate_id == "abcdef123456"
    assert found[0].evaluation_sha256 == _sha(found[0].evaluation)


@pytest.mark.parametrize(
    "changed",
    [
        {"overall_status": "REJECTED"},
        {"formal_equivalence": {"status": "NOT_RUN"}},
        {"stages": {"compilation": {"status": "FAIL"}}},
        {
            "stages": {
                "compilation": {"status": "PASS"},
                "functional_simulation": {"status": "PASS"},
                "generic_synthesis": {"status": "FAIL"},
            }
        },
    ],
)
def test_scan_rejects_failed_gates(tmp_path, monkeypatch, changed):
    _, root, evidence, data, plan = _fixture(tmp_path, monkeypatch)
    evidence.write_text(json.dumps({**data, **changed}))
    assert ppa.scan(root, plan) == []


def test_scan_fails_closed_on_changed_candidate_bytes(tmp_path, monkeypatch):
    _, root, evidence, _, plan = _fixture(tmp_path, monkeypatch)
    candidate = evidence.parents[2] / "candidate.v"
    candidate.write_text("module dut; wire b; endmodule\n")
    with pytest.raises(ValueError, match="changed since formal verification"):
        ppa.scan(root, plan)


def test_scan_is_data_driven_for_new_design_families(tmp_path, monkeypatch):
    _, root, evidence, _, plan = _fixture(tmp_path, monkeypatch)
    # Rename arbitrary example to a CVDP-style name, with no changes to runner code.
    moved = root / "trials" / "cvdp-new-design" / "my-model" / "seed-11" / "abcdef123456"
    moved.parent.mkdir(parents=True)
    orig = evidence.parents[2]
    orig.rename(moved)
    new_evidence = moved / "evaluations" / "abcdef123456-eval" / "evaluation.json"
    raw = json.loads(new_evidence.read_text())
    raw["request"]["candidate"]["rtl_files"][0]["path"] = str(moved / "candidate.v")
    new_evidence.write_text(json.dumps(raw))
    plan["designs"][0]["id"] = "cvdp-new-design"
    assert len(ppa.scan(root, plan)) == 1


def test_native_wrappers_do_not_assume_container_mount(tmp_path, monkeypatch):
    repo, root, _, _, _ = _fixture(tmp_path, monkeypatch)
    source = next((root / "trials").glob("*/*/*/*/candidate.v"))
    item = ppa.Eligible(
        "example",
        "abcdef123456",
        source.parent.parent,
        source,
        source.parent / "fake-evaluation.json",
        "0" * 64,
        repo / "benchmarks" / "test.toml",
        repo / "configs" / "toolchains" / "test.toml",
        "tb",
        "PASS",
    )
    flow = tmp_path / "orfs" / "flow"
    flow.mkdir(parents=True)
    pins = {
        "design": {
            "id": "example",
            "top_module": "dut",
            "config": "physical/config.mk",
            "constraints": "physical/constraint.sdc",
            "rtl": "physical/golden.v",
        },
        "physical": {"platform": "sky130hd"},
    }
    manifest = ppa._stage_native(flow, item, pins)
    assert set(manifest["design_nicknames"]) == {"baseline", "candidate"}
    wrapper = (flow / "designs" / "sky130hd" / "example_candidate" / "config.mk").read_text()
    assert "/work/" not in wrapper
    assert str(flow) in wrapper


def test_cli_scans_external_source_repository_without_copying_trials(tmp_path, monkeypatch, capsys):
    """The PPA runner may reside in a separate Git worktree."""
    import sys

    repo, results_root, _, _, plan = _fixture(tmp_path, monkeypatch)
    config = tmp_path / "plan.json"
    config.write_text(json.dumps(plan), encoding="utf-8")
    runner_root = tmp_path / "runner"
    runner_root.mkdir()
    monkeypatch.chdir(runner_root)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "auto_local_ppa",
            "--source-repo",
            str(repo),
            "--results-root",
            str(results_root),
            "--config",
            str(config),
        ],
    )
    assert ppa.main() == 0
    assert "VERIFIED_CANDIDATES=1" in capsys.readouterr().out
    assert (repo / "physical" / "golden.v").exists()
    assert not (runner_root / "experiments").exists()
