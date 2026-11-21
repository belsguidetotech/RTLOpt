"""Mocked workflow tests. No network, EDA, cluster or GitHub required."""

import json
from argparse import Namespace
from pathlib import Path

import pytest

from scripts.physical import auto_local_ppa as ppa
from scripts.physical import ppa_auto_pipeline as pipeline
from scripts.physical import ppa_exchange as exchange


def demo(tmp_path: Path, monkeypatch):
    repo = tmp_path / "cluster_repo"
    (repo / "configs" / "toolchains").mkdir(parents=True)
    (repo / "benchmarks").mkdir()
    (repo / "physical").mkdir()
    golden = repo / "physical" / "golden.v"
    golden.write_text("module demo(input a, output y); assign y=a; endmodule\n")
    manifest = repo / "benchmarks" / "demo.toml"
    manifest.write_text("name = 'demo'\n")
    pins = repo / "configs" / "toolchains" / "demo.toml"
    pins.write_text(
        '[design]\nrtl = "physical/golden.v"\nrtl_sha256 = "' + ppa.digest(golden) + '"\n'
    )
    results = repo / "experiments" / "run"
    attempt = results / "trials" / "demo" / "llm" / "seed-11" / "abcdef123456"
    (attempt / "evaluations" / "abc-eval").mkdir(parents=True)
    (attempt / "candidate.v").write_text("module demo(input a, output y); assign y=a; endmodule\n")
    (attempt / "proposal.json").write_text('{"source":"verified"}\n')
    report = {
        "candidate_id": attempt.name,
        "overall_status": "VERIFIED",
        "formal_equivalence": {"status": "PROVED"},
        "stages": {s: {"status": "PASS"} for s in ppa.GATES},
        "request": {
            "candidate": {
                "rtl_files": [
                    {
                        "path": str(attempt / "candidate.v"),
                        "sha256": ppa.digest(attempt / "candidate.v"),
                    }
                ]
            },
            "design_context": {
                "golden_rtl_files": [{"path": str(golden), "sha256": ppa.digest(golden)}]
            },
        },
    }
    evidence = attempt / "evaluations" / "abc-eval" / "evaluation.json"
    evidence.write_text(json.dumps(report))
    plan = {
        "designs": [
            {
                "id": "demo",
                "manifest": "benchmarks/demo.toml",
                "physical_pins": "configs/toolchains/demo.toml",
                "testbench_top": "demo_tb",
                "success_marker": "PASS",
            },
            {"id": "control-only", "manifest": "benchmarks/demo.toml"},
        ]
    }
    monkeypatch.setattr(ppa, "REPO", repo)
    return repo, results, plan, attempt, evidence


def local_clone(repo: Path, local: Path):
    for name in ("physical/golden.v", "benchmarks/demo.toml", "configs/toolchains/demo.toml"):
        target = local / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((repo / name).read_bytes())


def test_export_import_idempotent_and_scannable(tmp_path, monkeypatch):
    repo, results, plan, attempt, evidence = demo(tmp_path, monkeypatch)
    outbox = tmp_path / "cluster_outbox"
    assert exchange.export_verified(repo=repo, results_root=results, plan=plan, outbox=outbox) == {
        "verified": 1,
        "exported": 1,
    }
    assert exchange.export_verified(repo=repo, results_root=results, plan=plan, outbox=outbox) == {
        "verified": 1,
        "exported": 0,
    }
    package = next(outbox.glob("*/*"))
    assert exchange.verify_package(package, repo=repo)["candidate_id"] == "abcdef123456"
    local = tmp_path / "mac_repo"
    local.mkdir()
    local_clone(repo, local)
    dest = local / "experiments" / "ppa_imports"
    assert exchange.import_exchange(repo=local, inbox=outbox, destination=dest) == {
        "packages": 1,
        "imported": 1,
    }
    assert exchange.import_exchange(repo=local, inbox=outbox, destination=dest) == {
        "packages": 1,
        "imported": 0,
    }
    found = exchange.imported_candidates(repo=local, incoming=dest, plan=plan)
    assert len(found) == 1
    assert found[0].evaluation.read_bytes() == evidence.read_bytes()
    assert found[0].candidate.parent.is_relative_to(local)
    # No fake / migrated absolute paths in the untouched source evaluation JSON.
    assert str(attempt / "candidate.v") in found[0].evaluation.read_text()


def test_import_rejects_tampering(tmp_path, monkeypatch):
    repo, results, plan, *_ = demo(tmp_path, monkeypatch)
    outbox = tmp_path / "outbox"
    exchange.export_verified(repo=repo, results_root=results, plan=plan, outbox=outbox)
    package = next(outbox.glob("*/*"))
    (package / "candidate.v").write_text("module hijack; endmodule\n")
    with pytest.raises(ValueError, match="changed"):
        exchange.verify_package(package, repo=repo)


def test_import_rejects_wrong_local_golden(tmp_path, monkeypatch):
    repo, results, plan, *_ = demo(tmp_path, monkeypatch)
    outbox = tmp_path / "outbox"
    exchange.export_verified(repo=repo, results_root=results, plan=plan, outbox=outbox)
    local = tmp_path / "mac"
    local.mkdir()
    local_clone(repo, local)
    (local / "physical" / "golden.v").write_text("module wrong; endmodule\n")
    with pytest.raises(ValueError, match="golden"):
        exchange.import_exchange(
            repo=local, inbox=outbox, destination=local / "experiments" / "imported"
        )


def test_not_proven_not_exported(tmp_path, monkeypatch):
    repo, results, plan, _, evidence = demo(tmp_path, monkeypatch)
    report = json.loads(evidence.read_text())
    report["formal_equivalence"]["status"] = "FAIL"
    evidence.write_text(json.dumps(report))
    assert exchange.export_verified(
        repo=repo, results_root=results, plan=plan, outbox=tmp_path / "outbox"
    ) == {"verified": 0, "exported": 0}


def test_summary_control_and_pass_result(tmp_path, monkeypatch):
    repo, results, plan, *_ = demo(tmp_path, monkeypatch)
    item = ppa.scan(results, plan)[0]
    output = repo / "experiments" / "ppa_out"
    report = output / "demo" / "abcdef123456" / "local_ppa.json"
    report.parent.mkdir(parents=True)
    report.write_text(
        json.dumps(
            {
                "status": "PHYSICAL_PASS",
                "execution_backend": "docker_orfs",
                "evaluation_sha256": item.evaluation_sha256,
                "candidate_sha256": ppa.digest(item.candidate),
                "metrics": {"area": {"absolute_change": -1}},
            }
        )
    )
    rows = pipeline.summary(
        plan=plan, items=[item], output_root=output, csv_path=tmp_path / "summary.csv"
    )
    assert len(rows) == 2
    assert rows[0]["status"] == "PHYSICAL_PASS"
    assert rows[1]["status"] == "NO_VERIFIED_CANDIDATE"


def test_pipeline_once_idempotent_and_evaluates_when_authorized(tmp_path, monkeypatch):
    repo, results, plan, *_ = demo(tmp_path, monkeypatch)
    outbox = tmp_path / "outbox"
    exchange.export_verified(repo=repo, results_root=results, plan=plan, outbox=outbox)
    local = tmp_path / "mac"
    local.mkdir()
    local_clone(repo, local)
    config = tmp_path / "plan.json"
    config.write_text(json.dumps(plan))
    received = []

    def fake_evaluate(item, *, backend, orfs_checkout, output_root, timeout, threads):
        received.append((item.candidate_id, backend))
        receipt = output_root / item.design_key / item.candidate_id / "local_ppa.json"
        receipt.parent.mkdir(parents=True)
        receipt.write_text(
            json.dumps(
                {
                    "status": "PHYSICAL_PASS",
                    "execution_backend": "docker_orfs",
                    "candidate_sha256": ppa.digest(item.candidate),
                    "evaluation_sha256": item.evaluation_sha256,
                    "metrics": {},
                }
            )
        )

    monkeypatch.setattr(ppa, "evaluate", fake_evaluate)
    args = Namespace(
        repo=local,
        config=config,
        ssh_host=None,
        inbox=outbox,
        imported_root=local / "experiments" / "imports",
        output_root=local / "experiments" / "output",
        orfs_checkout=local,
        summary_csv=local / "summary.csv",
        execute=True,
        backend="docker",
        timeout_seconds=20,
        threads=2,
    )
    assert pipeline.tick(args)[0]["status"] == "PHYSICAL_PASS"
    assert len(received) == 1
    assert pipeline.tick(args)[0]["status"] == "PHYSICAL_PASS"
    assert len(received) == 1  # Idempotent: no extra physical evaluation


def test_sync_is_pure_arg_list_and_uses_configured_host(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "_command", lambda args, **kwargs: calls.append(args))
    pipeline.sync_cluster(
        host="bellahe@cluster.example.edu",
        remote_runner="/home/a/ppa",
        remote_repo="/home/a/gpu",
        remote_python="/usr/bin/python3",
        remote_plan="configs/experiments/physical.json",
        remote_results=["/home/a/experiments/a", "/home/a/experiments/b"],
        remote_outbox="/home/a/outbox",
        local_inbox=tmp_path / "received",
    )
    assert len(calls) == 3
    assert calls[0][0] == "ssh" and calls[2][0] == "rsync"
    assert "bellahe@cluster.example.edu" in calls[2][-2]
    with pytest.raises(ValueError, match="Unsafe SSH"):
        pipeline.sync_cluster(
            host="bad;whoami",
            remote_runner="x",
            remote_repo="x",
            remote_python="python",
            remote_plan="x",
            remote_results=["x"],
            remote_outbox="x",
            local_inbox=tmp_path,
        )


def test_launchd_agent_is_one_shot_and_requires_explicit_execution(tmp_path):
    import plistlib

    from scripts.physical import install_launchd_ppa

    repo = tmp_path / "localrepo"
    script = repo / "scripts" / "physical" / "ppa_auto_pipeline.py"
    script.parent.mkdir(parents=True)
    script.write_text("# stub\n")
    args = tmp_path / "automation.args"
    args.write_text("--execute\n--repo\n" + str(repo) + "\n")
    target = tmp_path / "agent.plist"
    result = install_launchd_ppa.create_plist(
        repo=repo,
        args_file=args,
        python=Path(__import__("sys").executable),
        interval=300,
        label="org.rtlrecipe.local-ppa",
        destination=target,
    )
    assert result == target
    config = plistlib.loads(target.read_bytes())
    assert config["StartInterval"] == 300
    assert config["ProgramArguments"][3].startswith("@")
    assert config["RunAtLoad"]
    with pytest.raises(FileExistsError):
        install_launchd_ppa.create_plist(
            repo=repo,
            args_file=args,
            python=Path(__import__("sys").executable),
            interval=300,
            label="org.rtlrecipe.local-ppa",
            destination=target,
        )
    args.write_text("--watch-seconds\n300\n")
    with pytest.raises(ValueError, match="must use --execute"):
        install_launchd_ppa.create_plist(
            repo=repo,
            args_file=args,
            python=Path(__import__("sys").executable),
            interval=300,
            label="org.rtlrecipe.local-ppa",
            destination=tmp_path / "bad.plist",
        )
