"""Offline Git worktree + mocked GitHub results-only automation tests.

These tests never connect to GitHub, launch EDA, or modify the user's checkout.
They use a temporary bare git remote and an exact fake gh command adapter.
"""

import json
import subprocess
from pathlib import Path

import pytest

from agents.context import sha256_file
from agents.physical_automation import (
    PhysicalAutomation,
    PhysicalAutomationConfig,
    PhysicalAutomationError,
)
from agents.schemas import CandidateProposal
from scripts.physical.ppa_report import GATES, MARKER, PROFILES


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture
def environment(tmp_path: Path):
    root = tmp_path / "RTLOpt"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@localhost")
    git(root, "config", "user.name", "Test automation")
    manifest_dir = root / "benchmarks" / "counter_12"
    manifest_dir.mkdir(parents=True)
    (manifest_dir / "design.toml").write_text(
        '[design]\nid = "counter_12"\nsource = "RTLLM"\nsource_kind = "open_source"\n'
        'top_module = "verified_counter_12"\n[files]\nrtl = ["golden.v"]\n'
        'testbenches = ["tb.v"]\nspecification = "spec.txt"\n'
    )
    (manifest_dir / "golden.v").write_text("module verified_counter_12; endmodule\n")
    (manifest_dir / "tb.v").write_text("module tb; endmodule\n")
    (manifest_dir / "spec.txt").write_text("spec\n")
    baseline = root / "baseline_report.json"
    baseline.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "created_at_utc": "2026-11-14T00:00:00Z",
                "overall_status": "PASS",
                "design": {"id": "counter_12", "top_module": "verified_counter_12"},
                **{
                    name: {}
                    for name in (
                        "compilation",
                        "functional_validation",
                        "generic_synthesis",
                        "technology_mapping",
                        "formal_equivalence",
                        "physical_ppa",
                        "power",
                        "energy",
                        "reproducibility",
                    )
                },
            }
        )
    )
    pins = root / "configs" / "toolchains" / "openroad_orfs.toml"
    pins.parent.mkdir(parents=True)
    pins.write_text(
        '[source]\ncommit = "abc"\n'
        '[container]\nimage = "test/image"\n'
        '[design]\nid = "counter_12"\ntop_module = "verified_counter_12"\n'
        'rtl = "benchmarks/counter_12/golden.v"\n'
        f'rtl_sha256 = "{sha256_file(manifest_dir / "golden.v")}"\n'
        'config = "physical/config.mk"\nconstraints = "physical/constraints.sdc"\n'
        "[physical]\nclock_period_ns = 10.0\n"
    )
    physical = root / "physical"
    physical.mkdir()
    (physical / "config.mk").write_text("export DESIGN_NAME = verified_counter_12\n")
    (physical / "constraints.sdc").write_text("create_clock -period 10 clk\n")
    workflow = root / ".github/workflows/rtlrecipe-candidate-ppa.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: RTLRecipe Candidate PPA\n")
    for relative in (
        ".python-version",
        "pyproject.toml",
        "uv.lock",
        "agents/candidate_validation.py",
        "agents/context.py",
        "agents/schemas.py",
        "rtlbaseline/config.py",
        "rtlbaseline/oracle_dependencies.py",
        "rtlbaseline/sv_bundle.py",
        "rtlbaseline/native_pilot.py",
        "rtlbaseline/native_expansion.py",
        "rtlbaseline/backends/base.py",
        "scripts/physical/synth_compat.tcl",
        "scripts/physical/normalize_mapped_netlist.py",
        "scripts/physical/verify_candidate.py",
        "scripts/physical/orfs_job.py",
        "scripts/physical/ppa_report.py",
        "rtlbaseline/backends/orfs_pair.py",
        "rtlbaseline/backends/openroad.py",
        "rtlbaseline/backends/physical_profiles.py",
        "rtlbaseline/backends/cdc_physical.py",
        "scripts/physical/combinational_cts.py",
        "agents/physical_selection.py",
        "rtlbaseline/stages/equivalence.py",
        "rtlbaseline/stages/simulation.py",
        "rtlbaseline/stages/compile.py",
        "rtlbaseline/stages/synthesis.py",
    ):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# fixture for parity checks\n")
    # Commit only reference inputs. Candidate is deliberately left untracked.
    git(
        root,
        "add",
        "benchmarks",
        "baseline_report.json",
        "configs",
        "physical",
        ".github",
        "scripts",
        "rtlbaseline",
        "agents",
        ".python-version",
        "pyproject.toml",
        "uv.lock",
    )
    git(root, "commit", "-qm", "pinned benchmark")
    bare = tmp_path / "origin.git"
    git(root, "init", "--bare", "-q", str(bare))
    git(root, "remote", "add", "origin", str(bare))
    git(root, "push", "origin", "HEAD:refs/heads/test/counter12-physical")
    cid = "16f130e450ef"
    attempt = root / "experiments" / "counter_12" / cid
    attempt.mkdir(parents=True)
    candidate = attempt / "candidate.v"
    candidate.write_text("module verified_counter_12; wire different; endmodule \n")

    def digest(path: Path):
        return sha256_file(path)

    proposal = CandidateProposal(
        candidate_id=cid,
        model="test",
        reference_module="verified_counter_12",
        reference_rtl=str(manifest_dir / "golden.v"),
        spec_path=str(manifest_dir / "spec.txt"),
        baseline_report=str(baseline),
        rtl_path=str(candidate),
        hypothesis="dummy",
        parent_sha256=digest(manifest_dir / "golden.v"),
        spec_sha256=digest(manifest_dir / "spec.txt"),
        baseline_report_sha256=digest(baseline),
        candidate_sha256=digest(candidate),
        finish_reason="stop",
        repair_count=0,
        preflight_status="PASS",
        preflight_error=None,
        validation_errors=[],
        status="GENERATED_PREFLIGHT_PASSED",
    )
    proposal_path = attempt / "proposal.json"
    proposal_path.write_text(proposal.model_dump_json())
    config = PhysicalAutomationConfig(
        repo_root=root,
        proposal=proposal_path,
        manifest=manifest_dir / "design.toml",
        baseline_report=baseline,
        pins=pins,
        output_dir=attempt.parent,
        github_repo="test/repo",
        branch="test/counter12-physical",
        campaign_id="test-physical",
        testbench_top="tb",
        success_marker="PASS",
        allow_push=True,
        poll_seconds=0.01,
        timeout_seconds=0.5,
    )
    return config, bare


class FakeCLI:
    def __init__(self, bare: Path, *, bad_sha=False, outcome="success"):
        self.bare = bare
        self.calls = []
        self.bad_sha = bad_sha
        self.outcome = outcome
        self.id = 987654
        self.gh_dispatch_count = 0
        self.result_overrides = {}

    def __call__(self, args, *, cwd, capture_output, text, check, timeout):
        self.calls.append(args)
        if args[0] != "gh":
            return subprocess.run(
                args,
                cwd=cwd,
                capture_output=capture_output,
                text=text,
                check=check,
                timeout=timeout,
            )
        if args[1:3] == ["workflow", "run"]:
            self.gh_dispatch_count += 1
            return subprocess.CompletedProcess(
                args, 0, f"https://github.com/test/repo/actions/runs/{self.id}\n", ""
            )
        if args[1:3] in (["run", "view"], ["api", f"repos/test/repo/actions/runs/{self.id}"]):
            commit = git(self.bare, "rev-parse", "refs/heads/test/counter12-physical")
            head = "f" * 40 if self.bad_sha else commit
            if args[1] == "api":
                payload = {
                    "head_sha": head,
                    "head_branch": "test/counter12-physical",
                    "status": "completed",
                    "conclusion": self.outcome,
                    "path": ".github/workflows/rtlrecipe-candidate-ppa.yml",
                    "event": "workflow_dispatch",
                    "run_attempt": 1,
                }
            elif "--log" in args:
                assert args[args.index("--attempt") + 1] == "1"
                root = Path(cwd)
                candidate_id = "16f130e450ef"
                manifest = root / "benchmarks/counter_12/design.toml"
                pins = root / "configs/toolchains/openroad_orfs.toml"
                result = {
                    "schema_version": "rtlrecipe.ppa_result.v1",
                    "status": "PASS",
                    "verification_status": "PASS",
                    "gates": dict.fromkeys(GATES, "PASS"),
                    "evidence_level": "worker_validated_results_only",
                    "energy": {"status": "NOT_MEASURED"},
                    "physical_profile": "single_clock",
                    "settings_sha256": "a" * 64,
                    "verification_sha256": "b" * 64,
                    "manifest_sha256": "c" * 64,
                    "run_id": str(self.id),
                    "run_attempt": 1,
                    "repo_commit": commit,
                    "candidate_path": f"physical/candidates/counter_12_{candidate_id}.v",
                    "candidate_rtl_sha256": sha256_file(
                        root / "experiments/counter_12" / candidate_id / "candidate.v"
                    ),
                    "golden_rtl_sha256": sha256_file(manifest.parent / "golden.v"),
                    "design_id": "counter_12",
                    "design_manifest_sha256": sha256_file(manifest),
                    "pins_sha256": sha256_file(pins),
                    "orfs_commit": "abc",
                    "container_image": "test/image",
                    "testbench_top": "tb",
                    "success_marker": "PASS",
                    "metrics": {
                        name: {
                            "status": "COMPARABLE",
                            "endpoint": "post_route",
                            "unit": "fixture",
                            "settings_sha256": "a" * 64,
                            "baseline": 10.0,
                            "candidate": 10.0,
                            "absolute_change": 0.0,
                            "relative_change_pct": 0.0,
                        }
                        for name in PROFILES["single_clock"]
                    },
                }
                result.update(self.result_overrides)
                return subprocess.CompletedProcess(args, 0, MARKER + json.dumps(result), "")
            else:
                payload = {
                    "headSha": head,
                    "headBranch": "test/counter12-physical",
                    "status": "completed",
                    "workflowName": "RTLRecipe Candidate PPA (OSS CAD + OpenROAD)",
                    "conclusion": self.outcome,
                    "url": f"https://github.com/test/repo/actions/runs/{self.id}",
                }
            return subprocess.CompletedProcess(args, 0, json.dumps(payload), "")
        raise AssertionError(f"Unexpected gh invocation: {args}")


def fake_verifier(**kw):
    directory = Path(kw["output_dir"])
    directory.mkdir(parents=True)
    root = Path(kw["repo_root"])
    record = {
        "status": "PASS",
        "design_id": "counter_12",
        "manifest_sha256": sha256_file(kw["manifest_path"]),
        "pins_sha256": sha256_file(kw["pins_file"]),
        "candidate_sha256": sha256_file(root / kw["candidate"]),
        "golden_sha256": sha256_file(root / "benchmarks/counter_12/golden.v"),
        "testbench_top": kw["testbench_top"],
        "success_marker": kw["success_marker"],
        "stages": {
            name: {"status": "PASS"}
            for name in (
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "generic_synthesis",
            )
        },
    }
    (directory / "verification.json").write_text(json.dumps(record))
    return record


def build(environment, monkeypatch, *, bad_sha=False, outcome="success", fake=None):
    config, bare = environment
    monkeypatch.setattr(PhysicalAutomation, "_verify_remote", lambda self: None)
    cli = fake if fake is not None else FakeCLI(bare, bad_sha=bad_sha, outcome=outcome)
    job = PhysicalAutomation(config, runner=cli, verifier=fake_verifier)

    return job, cli


def test_publishes_only_candidate_on_isolated_remote_and_resumes(environment, monkeypatch):
    config, bare = environment
    original_status = git(config.repo_root, "status", "--porcelain")
    job, cli = build(environment, monkeypatch)
    result = job.run()
    assert result["status"] == "COMPLETE"
    assert result["physical_selection"]["status"] == "NO_GAIN"
    assert result["physical_selection"]["promotion_eligible"] is False
    assert json.loads(Path(result["result_path"]).read_text())["evidence_level"] == (
        "worker_validated_results_only"
    )
    assert not any(args[:3] == ["gh", "run", "download"] for args in cli.calls)
    assert cli.gh_dispatch_count == 1
    with job._exclusive():
        pass
    assert git(config.repo_root, "status", "--porcelain") != ""  # untracked candidate remains
    assert git(config.repo_root, "status", "--porcelain").startswith(original_status[:5])
    # Inspect published commit directly from the temporary bare remote.
    source = subprocess.run(
        [
            "git",
            "--git-dir",
            str(bare),
            "show",
            f"refs/heads/{config.branch}:{job.published_path}",
        ],
        capture_output=True,
        check=True,
    ).stdout
    assert source == job.candidate.read_bytes()
    assert job.run()["status"] == "COMPLETE"
    assert cli.gh_dispatch_count == 1


def test_declines_wrong_gh_run_sha_without_result_collection(environment, monkeypatch):
    job, cli = build(environment, monkeypatch, bad_sha=True)
    with pytest.raises(PhysicalAutomationError, match="provenance"):
        job.run()
    assert cli.gh_dispatch_count == 1
    assert job._read_session()["stage"] == "DISPATCH_INTENT"
    with job._exclusive():
        pass
    assert not any(args[:3] == ["gh", "run", "download"] for args in cli.calls)


def test_failed_gh_run_cannot_be_promoted(environment, monkeypatch):
    job, cli = build(environment, monkeypatch, outcome="failure")
    with pytest.raises(PhysicalAutomationError, match="concluded failure"):
        job.run()
    assert job._read_session()["stage"] == "DISPATCHED"
    assert job._read_session()["terminal_run"]["conclusion"] == "failure"
    with pytest.raises(PhysicalAutomationError, match="concluded failure"):
        job.run()
    assert cli.gh_dispatch_count == 1


def test_reuse_existing_run_skips_dispatch(environment, monkeypatch):
    job, cli = build(environment, monkeypatch)
    job._publish()  # Simulate a candidate already committed by an earlier Actions run.
    result = job.run(reuse_run_id=cli.id)
    assert result["run_id"] == cli.id
    assert cli.gh_dispatch_count == 0
    assert job._read_session()["stage"] == "RESULTS_COLLECTED"


def test_refuses_invalid_branch_and_mutated_designer_candidate(environment):
    config, _ = environment
    from dataclasses import replace

    with pytest.raises(PhysicalAutomationError, match="test/"):
        PhysicalAutomation(replace(config, branch="main"))
    candidate = config.proposal.parent / "candidate.v"
    candidate.write_text(candidate.read_text() + "// unapproved change")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        PhysicalAutomation(config)


def test_does_not_publish_when_local_formal_gate_fails(environment, monkeypatch):
    job, cli = build(environment, monkeypatch)

    def failed(**kw):
        result = fake_verifier(**kw)
        result["stages"]["formal_equivalence"]["status"] = "FAIL"
        Path(kw["output_dir"], "verification.json").write_text(json.dumps(result))
        return result

    job._verifier = failed
    with pytest.raises(PhysicalAutomationError, match="correctness gates"):
        job.run()
    assert not any(args[:2] == ["git", "push"] for args in cli.calls)
    assert cli.gh_dispatch_count == 0


def test_session_changes_fail_closed(environment, monkeypatch):
    job, _ = build(environment, monkeypatch)
    job.folder.mkdir(parents=True)
    job.session_path.write_text(json.dumps({"stage": "VERIFIED", "input_digest": "a" * 64}))
    with pytest.raises(PhysicalAutomationError, match="frozen candidate"):
        job.run()


def test_resume_requires_adopt_run_id_after_dispatch_unknown(environment, monkeypatch):
    job, cli = build(environment, monkeypatch, bad_sha=True)
    with pytest.raises(PhysicalAutomationError):
        job.run()
    with pytest.raises(PhysicalAutomationError, match="adopt-run-id"):
        job.run()
    cli.bad_sha = False
    result = job.run(adopt_run_id=cli.id)
    assert result["status"] == "COMPLETE"
    assert cli.gh_dispatch_count == 1


def test_remote_workflow_pin_drift_prevents_publication(environment, monkeypatch):
    job, cli = build(environment, monkeypatch)
    workflow = job.repo / ".github/workflows/rtlrecipe-candidate-ppa.yml"
    workflow.write_text(workflow.read_text() + "# uncommitted change\n")
    with pytest.raises(
        PhysicalAutomationError, match="remote branch differs|Remote branch differs"
    ):
        job.run()
    assert cli.gh_dispatch_count == 0
    # No new candidate RTL was committed/pushed.
    assert git(job.repo, "status", "--porcelain")


def test_collected_result_change_fails_without_new_dispatch(environment, monkeypatch):
    job, cli = build(environment, monkeypatch)
    job._publish()
    first = job.run(reuse_run_id=cli.id)
    Path(first["result_path"]).write_text("TAMPERED")
    with pytest.raises(PhysicalAutomationError, match="Saved PPA result changed"):
        job.run()
    assert cli.gh_dispatch_count == 0


def test_modified_testbench_changes_frozen_session_identity(environment, monkeypatch):
    job, cli = build(environment, monkeypatch)
    job._publish()
    job.run(reuse_run_id=cli.id)
    (job.repo / "benchmarks/counter_12/tb.v").write_text("module tb; wire mismatch; endmodule\n")
    newer = PhysicalAutomation(job.c, runner=cli, verifier=fake_verifier)
    with pytest.raises(PhysicalAutomationError, match="frozen candidate/settings"):
        newer.run()


def test_reuse_without_published_candidate_cannot_push(environment, monkeypatch):
    job, cli = build(environment, monkeypatch)
    with pytest.raises(
        PhysicalAutomationError, match="Reuse requires candidate RTL already published"
    ):
        job.run(reuse_run_id=cli.id)
    assert cli.gh_dispatch_count == 0
    assert not any(args[:2] == ["git", "push"] for args in cli.calls)
    assert job._read_session()["stage"] == "VERIFIED"


def test_auto_creates_remote_branch_only_with_opt_in(environment, monkeypatch):
    from dataclasses import replace

    config, bare = environment
    branch = "physical/rtlrecipe-automatic-test"
    auto = replace(config, branch=branch, create_branch=True)
    job, cli = build((auto, bare), monkeypatch)
    commit = job._publish()
    assert git(bare, "rev-parse", f"refs/heads/{branch}") == commit
    assert cli.gh_dispatch_count == 0
    published = subprocess.run(
        ["git", "--git-dir", str(bare), "show", f"{branch}:{job.published_path}"],
        capture_output=True,
        check=True,
    ).stdout
    assert published == job.candidate.read_bytes()


def test_missing_physical_branch_is_not_auto_created_without_opt_in(environment, monkeypatch):
    from dataclasses import replace

    config, bare = environment
    branch = "physical/rtlrecipe-not-authorized"
    job, cli = build((replace(config, branch=branch), bare), monkeypatch)
    with pytest.raises(PhysicalAutomationError, match="does not exist"):
        job._publish()
    assert git(bare, "for-each-ref", "--format=%(refname)", f"refs/heads/{branch}") == ""
    assert cli.gh_dispatch_count == 0


def test_failed_local_verification_never_creates_remote_branch(environment, monkeypatch):
    from dataclasses import replace

    config, bare = environment
    branch = "physical/rtlrecipe-failed-gate"
    job, cli = build((replace(config, branch=branch, create_branch=True), bare), monkeypatch)

    def invalid(**kwargs):
        verification = fake_verifier(**kwargs)
        verification["stages"]["formal_equivalence"]["status"] = "FAIL"
        Path(kwargs["output_dir"], "verification.json").write_text(json.dumps(verification))
        return verification

    job._verifier = invalid
    with pytest.raises(PhysicalAutomationError, match="correctness gates"):
        job.run()
    assert git(bare, "for-each-ref", "--format=%(refname)", f"refs/heads/{branch}") == ""
    assert cli.gh_dispatch_count == 0


def test_auto_create_refuses_branch_outside_physical_namespace(environment):
    from dataclasses import replace

    config, _ = environment
    with pytest.raises(PhysicalAutomationError, match="physical/ branches"):
        PhysicalAutomation(replace(config, create_branch=True))


@pytest.mark.parametrize(
    "overrides",
    [
        {"candidate_rtl_sha256": "f" * 64},
        {"run_attempt": 2},
        {"gates": {}},
        {"evidence_level": "independent_replay"},
    ],
)
def test_invalid_worker_result_never_collected(environment, monkeypatch, overrides):
    job, cli = build(environment, monkeypatch)
    cli.result_overrides = overrides
    with pytest.raises(ValueError):
        job.run()
    assert job._read_session()["stage"] == "SUCCEEDED"
    assert not (job.folder / "ppa_results.json").exists()
    assert cli.gh_dispatch_count == 1
