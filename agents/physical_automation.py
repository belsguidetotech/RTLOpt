"""Opt-in, resumable GitHub Actions physical-PPA orchestration.

A DESIGNER proposal is not trusted. Candidate bytes are checked against the
frozen baseline and re-verified locally before publication. Publication uses an
isolated temporary Git worktree: the user's checkout and dirty files are never
staged or committed. Only an explicitly named test/automation branch is pushed.

GitHub run provenance is checked independently from the downloaded comparison.
The existing physical ingester independently validates the original files when
replay_evaluation runs. The append-only Coordinator/Learner ledger owns promotion.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from agents.candidate_handoff import build_evaluation_request
from agents.context import load_design_context, sha256_file
from agents.physical_feedback import load_attached_feedback
from agents.schemas import EvaluationPolicy, EvaluationResult
from scripts.physical.verify_candidate import GATES, verify_candidate

WORKFLOW = "counter12-candidate-ppa.yml"
ARTIFACT = "counter12-candidate-paired-ppa"
WORKFLOW_TITLE = "Counter12 Candidate PPA (OSS CAD + OpenROAD)"
GENERIC_WORKFLOW = "rtlrecipe-candidate-ppa.yml"
GENERIC_ARTIFACT = "rtlrecipe-candidate-paired-ppa"
GENERIC_WORKFLOW_TITLE = "RTLRecipe Candidate PPA (OSS CAD + OpenROAD)"
RUN_LINK = re.compile(r"https://github\.com/[^\s/]+/[^\s/]+/actions/runs/(\d+)")
REPO_NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
CAMPAIGN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
STAGES = (
    "NEW",
    "VERIFIED",
    "PUBLISHED",
    "DISPATCH_INTENT",
    "DISPATCHED",
    "SUCCEEDED",
    "DOWNLOADED",
    "REPLAYED",
    "ATTACHED",
)


class PhysicalAutomationError(RuntimeError):
    """No evidence can be promoted because an orchestration invariant failed."""


@dataclass(frozen=True)
class PhysicalAutomationConfig:
    repo_root: Path
    proposal: Path
    manifest: Path
    baseline_report: Path
    pins: Path
    output_dir: Path
    artifact_dir: Path
    github_repo: str
    branch: str
    campaign_id: str
    testbench_top: str = "counter_12_tb"
    success_marker: str = "Your Design Passed"
    liberty: Path | None = None
    poll_seconds: float = 20.0
    timeout_seconds: float = 7200.0
    allow_push: bool = False
    workflow: str = WORKFLOW
    create_branch: bool = False


class PhysicalAutomation:
    """One candidate, one pinned GitHub run, one immutable Evaluator replay."""

    def __init__(
        self,
        config: PhysicalAutomationConfig,
        *,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        verifier: Callable[..., dict[str, Any]] = verify_candidate,
    ) -> None:
        self.c = config
        self._runner = runner
        self._sleep = sleep
        self._clock = clock
        self._verifier = verifier
        if not REPO_NAME.fullmatch(config.github_repo):
            raise PhysicalAutomationError("Invalid owner/repository name")
        if (
            not config.branch.startswith(("test/", "automation/", "physical/"))
            or ".." in config.branch
            or "//" in config.branch
            or config.branch.endswith(("/", ".lock", "."))
            or not re.fullmatch(r"[A-Za-z0-9._/-]{1,120}", config.branch)
        ):
            raise PhysicalAutomationError(
                "Physical publication requires a safe test/, automation/, or physical/ branch"
            )
        if config.create_branch and not config.branch.startswith("physical/"):
            raise PhysicalAutomationError(
                "Automatic branch creation is restricted to physical/ branches"
            )
        if not CAMPAIGN_ID.fullmatch(config.campaign_id):
            raise PhysicalAutomationError("Invalid physical campaign ID")
        if config.workflow not in (WORKFLOW, GENERIC_WORKFLOW):
            raise PhysicalAutomationError(
                "Only reviewed Counter12 or generic RTLRecipe workflows are supported"
            )
        self.generic = config.workflow == GENERIC_WORKFLOW
        if config.poll_seconds <= 0 or config.timeout_seconds <= 0:
            raise PhysicalAutomationError("Polling interval and timeout must be positive")
        self.repo = config.repo_root.resolve(strict=True)
        self.manifest = config.manifest.resolve(strict=True)
        self.baseline = config.baseline_report.resolve(strict=True)
        self.pins = config.pins.resolve(strict=True)
        self.proposal = config.proposal.resolve(strict=True)
        self.output_dir = config.output_dir.resolve()
        self.artifacts_dir = config.artifact_dir.resolve()
        self.liberty = config.liberty.resolve(strict=True) if config.liberty else None
        self.context = load_design_context(self.manifest, self.baseline)
        if self.generic:
            from scripts.physical.verify_candidate import validate_design_contract

            contract = validate_design_contract(
                self.repo, manifest_path=self.manifest, pins_file=self.pins
            )
            if contract["design_id"] != self.context.design_id or (
                contract["top_module"] != self.context.top_module
            ):
                raise PhysicalAutomationError("Manifest and physical pins context mismatch")
        elif (
            self.context.design_id != "counter_12"
            or self.context.top_module != "verified_counter_12"
        ):
            raise PhysicalAutomationError("Legacy pinned workflow supports Counter12 only")
        request, root = build_evaluation_request(
            self.proposal,
            context=self.context,
            policy=EvaluationPolicy(),
            campaign_id=config.campaign_id,
            evaluation_id="physical-prepublication-check",
        )
        self.candidate_root = root
        if self.candidate_root.parent != self.output_dir:
            raise PhysicalAutomationError(
                "Proposal must be one child of the selected output directory"
            )
        self.candidate = Path(request.candidate.rtl_files[0].path)
        if self.candidate.suffix != ".v" or not self.candidate.is_relative_to(self.repo):
            raise PhysicalAutomationError("Candidate must be a repository-contained .v file")
        self.candidate_hash = request.candidate.rtl_files[0].sha256
        self.golden_hash = self.context.golden_rtl_files[0].sha256
        self.candidate_id = request.candidate.candidate_id
        publish_prefix = self.context.design_id if self.generic else "counter12"
        if not re.fullmatch(r"[A-Za-z0-9_]+", publish_prefix):
            raise PhysicalAutomationError("Unsafe design identifier for physical publication")
        self.published_path = f"physical/candidates/{publish_prefix}_{self.candidate_id}.v"
        self.folder = self.candidate_root / "physical_automation" / config.campaign_id
        self.session_path = self.folder / "session.json"
        self.lock_path = self.folder / "session.lock"
        code_relpaths = (
            "agents/physical_automation.py",
            "agents/run_campaign.py",
            "agents/physical_selection.py",
            "agents/coordinator.py",
            "agents/evaluation_engine.py",
            "agents/physical_evidence.py",
            "agents/learning_engine.py",
            "agents/physical_feedback.py",
            "scripts/physical/automate_candidate.py",
            "scripts/physical/replay_evaluation.py",
            "scripts/physical/attach_evaluation.py",
            "scripts/physical/synth_compat.tcl",
            "scripts/physical/normalize_mapped_netlist.py",
            "scripts/physical/verify_candidate.py",
            "rtlbaseline/backends/orfs_pair.py",
            "rtlbaseline/backends/openroad.py",
        )
        code_hashes = {
            rel: sha256_file(self.repo / rel) if (self.repo / rel).is_file() else None
            for rel in code_relpaths
        }
        self.input_record = {
            "schema_version": "1.0",
            "candidate_id": self.candidate_id,
            "design_context_sha256": hashlib.sha256(
                json.dumps(self.context.model_dump(mode="json"), sort_keys=True).encode()
            ).hexdigest(),
            "local_code_sha256": code_hashes,
            "workflow_sha256": sha256_file(self.repo / ".github" / "workflows" / config.workflow)
            if (self.repo / ".github" / "workflows" / config.workflow).is_file()
            else None,
            "candidate_sha256": self.candidate_hash,
            "golden_sha256": self.golden_hash,
            "proposal_sha256": sha256_file(self.proposal),
            "manifest_sha256": sha256_file(self.manifest),
            "baseline_sha256": sha256_file(self.baseline),
            "pins_sha256": sha256_file(self.pins),
            "liberty_sha256": sha256_file(self.liberty) if self.liberty else None,
            "github_repo": config.github_repo,
            "branch": config.branch,
            "workflow": config.workflow,
            "candidate_path": self.published_path,
            "campaign_id": config.campaign_id,
            "testbench_top": config.testbench_top,
            "success_marker": config.success_marker,
        }
        if config.create_branch:
            self.input_record["auto_create_branch"] = True
        self.input_digest = hashlib.sha256(
            json.dumps(self.input_record, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    def _cmd(self, args: list[str], *, cwd: Path | None = None, allow_failure: bool = False) -> str:
        result = self._runner(
            args, cwd=str(cwd or self.repo), capture_output=True, text=True, check=False
        )
        if result.returncode and not allow_failure:
            message = ((result.stderr or "") + " " + (result.stdout or "")).strip()
            raise PhysicalAutomationError(
                f"Command failed ({args[0]} {args[1] if len(args) > 1 else ''}): {message[:1200]}"
            )
        return result.stdout.strip()

    def _json_cmd(self, args: list[str]) -> dict[str, Any]:
        try:
            result = json.loads(self._cmd(args))
        except (json.JSONDecodeError, TypeError) as exc:
            raise PhysicalAutomationError("Command did not return valid JSON") from exc
        if not isinstance(result, dict):
            raise PhysicalAutomationError("Expected a JSON object from CLI")
        return result

    def _read_session(self) -> dict[str, Any]:
        if self.session_path.is_symlink():
            raise PhysicalAutomationError("Orchestration session symlink refused")
        if not self.session_path.exists():
            return {"schema_version": "1.0", "input_digest": self.input_digest, "stage": "NEW"}
        session = json.loads(self.session_path.read_text(encoding="utf-8"))
        if session.get("input_digest") != self.input_digest or session.get("stage") not in STAGES:
            raise PhysicalAutomationError("Existing session differs from frozen candidate/settings")
        return session

    def _save(self, session: dict[str, Any], stage: str, **values: Any) -> None:
        if STAGES.index(stage) < STAGES.index(session["stage"]):
            raise PhysicalAutomationError("Orchestration stage cannot move backwards")
        session.update(values)
        session["stage"] = stage
        print(f"[RTLOpt physical] {self.candidate_id}: {stage}", file=sys.stderr, flush=True)
        self.folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=self.folder,
            prefix=".session-",
            suffix=".json",
            mode="w",
            encoding="utf-8",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump(session, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(self.session_path)

    @contextmanager
    def _exclusive(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise PhysicalAutomationError(
                f"Physical run already locked at {self.lock_path}; inspect before removing a stale lock"
            ) from exc
        try:
            os.write(fd, f"pid={os.getpid()}\n".encode())
            os.close(fd)
            yield
        finally:
            self.lock_path.unlink(missing_ok=True)

    def _verify_remote(self) -> None:
        remote_url = self._cmd(["git", "remote", "get-url", "origin"])
        owner, name = self.c.github_repo.split("/")
        matched = re.fullmatch(
            r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([^/]+)/([^/]+?)(?:\.git)?/?",
            remote_url,
        )
        if not matched or matched.group(1) != owner or matched.group(2) != name:
            raise PhysicalAutomationError("Git origin does not match --github-repo")
        self._cmd(["git", "check-ref-format", "--branch", self.c.branch])
        actual_root = self._cmd(["git", "rev-parse", "--show-toplevel"])
        if Path(actual_root).resolve() != self.repo:
            raise PhysicalAutomationError("Git checkout differs from --repo-root")

    def _verify_local(self, session: dict[str, Any]) -> None:
        path = self.folder / "verification" / "verification.json"
        if path.is_symlink():
            raise PhysicalAutomationError("Local verification report symlink refused")
        if path.is_file():
            record = json.loads(path.read_text(encoding="utf-8"))
        else:
            if path.parent.exists():
                raise PhysicalAutomationError(
                    "Partial verification folder exists; do not overwrite it"
                )
            kwargs = dict(
                repo_root=self.repo,
                candidate=str(self.candidate.relative_to(self.repo)),
                output_dir=path.parent,
                testbench_top=self.c.testbench_top,
                success_marker=self.c.success_marker,
            )
            if self.generic:
                kwargs.update(manifest_path=self.manifest, pins_file=self.pins)
            record = self._verifier(**kwargs)
        if (
            record.get("status") != "PASS"
            or record.get("candidate_sha256") != self.candidate_hash
            or record.get("golden_sha256") != self.golden_hash
            or record.get("testbench_top") != self.c.testbench_top
            or record.get("success_marker") != self.c.success_marker
            or any(record.get("stages", {}).get(g, {}).get("status") != "PASS" for g in GATES)
            or (
                self.generic
                and (
                    record.get("manifest_sha256") != sha256_file(self.manifest)
                    or record.get("pins_sha256") != sha256_file(self.pins)
                    or record.get("design_id") != self.context.design_id
                )
            )
            or not path.is_file()
        ):
            raise PhysicalAutomationError("Local verification did not prove all correctness gates")
        verification_hash = sha256_file(path)
        if session.get("verification_sha256") not in (None, verification_hash):
            raise PhysicalAutomationError("Persisted local verification changed")
        if session["stage"] == "NEW":
            self._save(session, "VERIFIED", verification_sha256=verification_hash)

    def _require_remote_parity(self, checkout: Path) -> None:
        """Require remote golden, testbench, workflow and physical pins to match.

        These are the inputs to the remote correctness/physical workflow; a run
        on an older branch is not equivalent to a run on local frozen inputs.
        """
        with self.pins.open("rb") as handle:
            pins = tomllib.load(handle)
        remote_inputs = [
            self.manifest,
            self.pins,
            *[Path(ref.path) for ref in self.context.golden_rtl_files],
            *[Path(ref.path) for ref in self.context.testbenches],
        ]
        if self.context.specification is not None:
            remote_inputs.append(Path(self.context.specification.path))
        if self.context.constraints is not None:
            remote_inputs.append(Path(self.context.constraints.path))
        for name in ("config", "constraints"):
            path = pins.get("design", {}).get(name)
            if not isinstance(path, str) or not path:
                raise PhysicalAutomationError(f"Physical pins omit the design {name} path")
            remote_inputs.append((self.repo / path).resolve(strict=True))
        remote_inputs.append(self.repo / ".github" / "workflows" / self.c.workflow)
        if self.generic:
            # The remote worker must run exactly the local reviewed verifier and
            # physically pinned parser; a stale test branch is not acceptable.
            for name in (
                "scripts/physical/synth_compat.tcl",
                "scripts/physical/normalize_mapped_netlist.py",
                "scripts/physical/verify_candidate.py",
                "scripts/physical/orfs_job.py",
                "rtlbaseline/backends/orfs_pair.py",
                "rtlbaseline/backends/openroad.py",
                "rtlbaseline/backends/physical_profiles.py",
                "scripts/physical/combinational_cts.py",
                "agents/physical_evidence.py",
                "agents/physical_selection.py",
                "rtlbaseline/stages/equivalence.py",
                "rtlbaseline/stages/simulation.py",
                "rtlbaseline/stages/compile.py",
                "rtlbaseline/stages/synthesis.py",
            ):
                remote_inputs.append(self.repo / name)
        for local in remote_inputs:
            if local.is_symlink() or not local.is_file() or not local.is_relative_to(self.repo):
                raise PhysicalAutomationError(f"Unsafe or absent frozen local input: {local}")
            relative = local.relative_to(self.repo)
            selected = checkout / relative
            if (
                selected.is_symlink()
                or not selected.is_file()
                or sha256_file(local) != sha256_file(selected)
            ):
                raise PhysicalAutomationError(
                    f"Remote branch differs from frozen local input: {relative}"
                )

    def _publish(self, *, reuse_only: bool = False) -> str:
        self._verify_remote()
        # Never publish on a protected branch or touch the user's checkout.
        # For explicitly approved runs, create the dedicated branch only AFTER
        # the independent local verification in run() succeeds.
        remote_ref = f"refs/heads/{self.c.branch}"
        output = self._cmd(["git", "ls-remote", "--heads", "origin", remote_ref])
        if not output:
            if not self.c.create_branch or reuse_only:
                raise PhysicalAutomationError("The dedicated remote test branch does not exist")
            pinned_head = self._cmd(["git", "rev-parse", "HEAD"])
            self._cmd(["git", "push", "origin", f"{pinned_head}:{remote_ref}"])
            output = self._cmd(["git", "ls-remote", "--heads", "origin", remote_ref])
            if not output or output.split()[0] != pinned_head:
                raise PhysicalAutomationError("Auto-created branch differs from frozen commit")
        self._cmd(["git", "fetch", "--no-tags", "origin", remote_ref])
        remote_sha = self._cmd(["git", "rev-parse", "FETCH_HEAD"])
        with tempfile.TemporaryDirectory(prefix="rtloopt-physical-worktree-") as temp:
            checkout = Path(temp) / "checkout"
            self._cmd(["git", "worktree", "add", "--detach", str(checkout), remote_sha])
            try:
                self._require_remote_parity(checkout)
                target = checkout / self.published_path
                if target.exists():
                    if target.is_symlink() or sha256_file(target) != self.candidate_hash:
                        raise PhysicalAutomationError(
                            "Remote candidate path contains different immutable RTL"
                        )
                    published_sha = remote_sha
                else:
                    if reuse_only:
                        raise PhysicalAutomationError(
                            "Reuse requires candidate RTL already published; will not mutate remote branch"
                        )
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(self.candidate, target)
                    if sha256_file(target) != self.candidate_hash:
                        raise PhysicalAutomationError("Published candidate copy has changed")
                    self._cmd(["git", "add", "--", self.published_path], cwd=checkout)
                    self._cmd(
                        [
                            "git",
                            "commit",
                            "-m",
                            f"Publish verified RTLOpt {self.candidate_id} for physical PPA",
                        ],
                        cwd=checkout,
                    )
                    if sha256_file(target) != self.candidate_hash:
                        raise PhysicalAutomationError("Commit hooks modified candidate RTL")
                    published_sha = self._cmd(["git", "rev-parse", "HEAD"], cwd=checkout)
                    self._cmd(
                        ["git", "push", "origin", f"HEAD:refs/heads/{self.c.branch}"], cwd=checkout
                    )
            finally:
                self._cmd(["git", "worktree", "remove", "--force", str(checkout)])
        observed = self._cmd(
            ["git", "ls-remote", "--exit-code", "--heads", "origin", f"refs/heads/{self.c.branch}"]
        ).split()[0]
        if observed != published_sha:
            raise PhysicalAutomationError("Remote branch changed during candidate publication")
        return published_sha

    def _dispatch(self, sha: str) -> int:
        args = [
            "gh",
            "workflow",
            "run",
            self.c.workflow,
            "--repo",
            self.c.github_repo,
            "--ref",
            self.c.branch,
            "-f",
            f"candidate_rtl={self.published_path}",
        ]
        if self.generic:
            args.extend(
                [
                    "-f",
                    f"manifest={self.manifest.relative_to(self.repo)}",
                    "-f",
                    f"pins={self.pins.relative_to(self.repo)}",
                    "-f",
                    f"testbench_top={self.c.testbench_top}",
                    "-f",
                    f"success_marker={self.c.success_marker}",
                ]
            )
        response = self._cmd(args)
        match = RUN_LINK.search(response)
        if not match:
            raise PhysicalAutomationError(
                "Dispatch did not return a GitHub run ID; inspect Actions before resuming"
            )
        run_id = int(match.group(1))
        self._check_run(run_id, sha)
        return run_id

    def _check_run(self, run_id: int, sha: str) -> dict[str, Any]:
        result = self._json_cmd(
            [
                "gh",
                "run",
                "view",
                str(run_id),
                "--repo",
                self.c.github_repo,
                "--json",
                "status,conclusion,headSha,headBranch,url,workflowName",
            ]
        )
        if result.get("headSha") != sha or result.get("headBranch") != self.c.branch:
            raise PhysicalAutomationError(
                "GitHub run provenance mismatches pushed candidate commit"
            )
        expected_title = GENERIC_WORKFLOW_TITLE if self.generic else WORKFLOW_TITLE
        if result.get("workflowName") != expected_title:
            raise PhysicalAutomationError("GitHub run uses a different workflow")
        expected_link = f"https://github.com/{self.c.github_repo}/actions/runs/{run_id}"
        if result.get("url") != expected_link:
            raise PhysicalAutomationError("GitHub run URL/repository mismatch")
        return result

    def _wait(self, run_id: int, sha: str) -> None:
        deadline = self._clock() + self.c.timeout_seconds
        while True:
            run = self._check_run(run_id, sha)
            if run.get("status") == "completed":
                if run.get("conclusion") != "success":
                    raise PhysicalAutomationError(
                        f"GitHub Actions run {run_id} concluded {run.get('conclusion')}; no promotion"
                    )
                return
            if self._clock() >= deadline:
                raise PhysicalAutomationError(f"GitHub run {run_id} timed out; resume later")
            print(
                f"[RTLOpt physical] GitHub run {run_id}: {run.get('status')}",
                file=sys.stderr,
                flush=True,
            )
            self._sleep(min(self.c.poll_seconds, max(0, deadline - self._clock())))

    def _check_download(self, root: Path, run_id: int, sha: str) -> None:
        evidence = root / "physical-evidence"
        comparison_path = evidence / "comparison.json"
        inputs_path = evidence / "inputs.json"
        verification_path = evidence / "verification" / "verification.json"
        for path in (comparison_path, inputs_path, verification_path):
            if path.is_symlink() or not path.is_file():
                raise PhysicalAutomationError(f"Missing physical download: {path}")
        comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
        manifest = json.loads(inputs_path.read_text(encoding="utf-8"))
        verification = json.loads(verification_path.read_text(encoding="utf-8"))
        if (
            comparison.get("status") != "PASS"
            or str(comparison.get("run_id")) != str(run_id)
            or comparison.get("repo_commit") != sha
            or comparison.get("candidate_rtl_sha256") != self.candidate_hash
            or comparison.get("golden_rtl_sha256") != self.golden_hash
            or comparison.get("candidate_path") != self.published_path
            or manifest.get("candidate_rtl_sha256") != self.candidate_hash
            or manifest.get("candidate_path") != self.published_path
            or verification.get("candidate_sha256") != self.candidate_hash
            or verification.get("candidate_path") != self.published_path
            or comparison.get("manifest_sha256") != sha256_file(inputs_path)
            or comparison.get("verification_sha256") != sha256_file(verification_path)
        ):
            raise PhysicalAutomationError("Downloaded PPA identity, run SHA, or hashes mismatched")
        flow = root / "OpenROAD-flow-scripts" / "flow"
        if self.generic:
            if (
                manifest.get("design_id") != self.context.design_id
                or manifest.get("pins_file") != str(self.pins.relative_to(self.repo))
                or manifest.get("input_hashes", {}).get("pins") != sha256_file(self.pins)
                or verification.get("manifest_sha256") != sha256_file(self.manifest)
                or verification.get("pins_sha256") != sha256_file(self.pins)
                or comparison.get("design_id") != self.context.design_id
            ):
                raise PhysicalAutomationError(
                    "Generic physical artifact design/pins identity mismatch"
                )
        for label in ("baseline", "candidate"):
            nickname = (
                manifest.get("design_nicknames", {}).get(label)
                if self.generic
                else f"counter_12_{label}"
            )
            if not isinstance(nickname, str) or not re.fullmatch(r"[A-Za-z0-9_]+", nickname):
                raise PhysicalAutomationError("Missing or invalid physical design nickname")
            path = flow / "logs" / "sky130hd" / nickname / "base" / "6_report.json"
            if not path.is_file():
                raise PhysicalAutomationError(f"Incomplete OpenROAD artifact: {path}")

    def _download(self, run_id: int, sha: str) -> Path:
        output = self.artifacts_dir / str(run_id)
        if output.exists():
            self._check_download(output, run_id, sha)
            return output
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".ppa-download-", dir=self.artifacts_dir) as temp:
            incoming = Path(temp) / "downloaded"
            incoming.mkdir()
            self._cmd(
                [
                    "gh",
                    "run",
                    "download",
                    str(run_id),
                    "--repo",
                    self.c.github_repo,
                    "-n",
                    GENERIC_ARTIFACT if self.generic else ARTIFACT,
                    "-D",
                    str(incoming),
                ]
            )
            self._check_download(incoming, run_id, sha)
            incoming.rename(output)
        return output

    def _read_evaluation(self, path: Path, run_id: int) -> EvaluationResult:
        if path.is_symlink() or not path.is_file():
            raise PhysicalAutomationError("Missing immutable evaluation report")
        result = EvaluationResult.model_validate_json(path.read_text(encoding="utf-8"))
        if (
            result.evaluation_id != self._evaluation_id(run_id)
            or result.campaign_id != self.c.campaign_id
            or result.candidate_id != self.candidate_id
            or result.request.candidate.rtl_files[0].sha256 != self.candidate_hash
            or result.request.design_context != self.context
            or result.request.candidate.proposal is None
            or result.request.candidate.proposal.sha256 != sha256_file(self.proposal)
            or result.formal_equivalence.status != "PROVED"
            or result.overall_status != "ELIGIBLE"
            or result.stages.get("physical_ppa") is None
            or result.stages["physical_ppa"].status != "PASS"
        ):
            raise PhysicalAutomationError(
                "Replayed evaluation is not a matching eligible physical result"
            )
        return result

    def _evaluation_id(self, run_id: int) -> str:
        return f"ppa-{run_id}-{self.candidate_id}-auto-01"

    def _replay(self, run_id: int, root: Path) -> Path:
        evaluation_id = self._evaluation_id(run_id)
        path = self.candidate_root / "evaluations" / evaluation_id / "evaluation.json"
        if not path.is_file():
            args = [
                sys.executable,
                "-m",
                "scripts.physical.replay_evaluation",
                "--proposal",
                str(self.proposal),
                "--manifest",
                str(self.manifest),
                "--baseline-report",
                str(self.baseline),
                "--physical-comparison",
                str(root / "physical-evidence" / "comparison.json"),
                "--physical-artifact-root",
                str(root),
                "--physical-pins",
                str(self.pins),
                "--testbench-top",
                self.c.testbench_top,
                "--success-marker",
                self.c.success_marker,
                "--campaign-id",
                self.c.campaign_id,
                "--evaluation-id",
                evaluation_id,
            ]
            if self.liberty:
                args.extend(["--liberty", str(self.liberty)])
            self._json_cmd(args)
        self._read_evaluation(path, run_id)
        return path

    def _attach(self, path: Path) -> dict[str, Any]:
        args = [
            sys.executable,
            "-m",
            "scripts.physical.attach_evaluation",
            "--evaluation",
            str(path),
            "--manifest",
            str(self.manifest),
            "--baseline-report",
            str(self.baseline),
            "--output-dir",
            str(self.output_dir),
            "--testbench-top",
            self.c.testbench_top,
            "--success-marker",
            self.c.success_marker,
        ]
        if self.liberty:
            args.extend(["--liberty", str(self.liberty)])
        attachment = self._json_cmd(args)
        if (
            attachment.get("evaluation_id") != path.parent.name
            or attachment.get("evaluation_status") != "ELIGIBLE"
            or attachment.get("physical_selection") not in ("NO_GAIN", "TRADEOFF", "IMPROVEMENT")
        ):
            raise PhysicalAutomationError(
                "Coordinator refused or misclassified physical evaluation"
            )
        learning_path = Path(attachment.get("learning_path", ""))
        verified_feedback = load_attached_feedback(
            learning_path, context=self.context, output_dir=self.output_dir
        )
        if attachment.get("feedback_for_designer") != verified_feedback:
            raise PhysicalAutomationError(
                "Coordinator feedback differs from hash-bound Learner record"
            )
        return {**attachment, "feedback_for_designer": verified_feedback}

    def run(
        self, *, adopt_run_id: int | None = None, reuse_run_id: int | None = None
    ) -> dict[str, Any]:
        """Execute/resume the pipeline; mutates GitHub only with explicit allow_push."""
        if not self.c.allow_push:
            raise PhysicalAutomationError("Explicit --allow-git-push is required")
        if adopt_run_id is not None and reuse_run_id is not None:
            raise PhysicalAutomationError("Cannot adopt and reuse different runs simultaneously")
        with self._exclusive():
            session = self._read_session()
            if session["stage"] == "ATTACHED":
                run_id = int(session["run_id"])
                existing_run = self._check_run(run_id, session["published_sha"])
                if (
                    existing_run.get("status") != "completed"
                    or existing_run.get("conclusion") != "success"
                ):
                    raise PhysicalAutomationError("Attached run is no longer confirmed successful")
                self._check_download(
                    self.artifacts_dir / str(run_id), run_id, session["published_sha"]
                )
                evaluation_path = (
                    self.candidate_root
                    / "evaluations"
                    / self._evaluation_id(run_id)
                    / "evaluation.json"
                )
                self._read_evaluation(evaluation_path, run_id)
                if sha256_file(evaluation_path) != session.get("evaluation_sha256"):
                    raise PhysicalAutomationError("Attached evaluation hash changed")
                learning_path = Path(session.get("learning_path", ""))
                if not learning_path.is_file() or sha256_file(learning_path) != session.get(
                    "learning_sha256"
                ):
                    raise PhysicalAutomationError("Attached Learner record hash changed")
                attachment = self._attach(evaluation_path)
                return self._result(session, attachment)
            self._verify_local(session)
            if STAGES.index(session["stage"]) < STAGES.index("PUBLISHED"):
                published_sha = self._publish(reuse_only=reuse_run_id is not None)
                self._save(session, "PUBLISHED", published_sha=published_sha)
            sha = session["published_sha"]
            if session["stage"] == "DISPATCH_INTENT":
                if adopt_run_id is None:
                    raise PhysicalAutomationError(
                        "Dispatch may have succeeded before a crash; use --adopt-run-id after confirming the exact GitHub run"
                    )
                self._check_run(adopt_run_id, sha)
                self._save(session, "DISPATCHED", run_id=adopt_run_id)
            if STAGES.index(session["stage"]) < STAGES.index("DISPATCHED"):
                if reuse_run_id is not None:
                    reused = self._check_run(reuse_run_id, sha)
                    if reused.get("status") != "completed" or reused.get("conclusion") != "success":
                        raise PhysicalAutomationError(
                            "Explicit reused run is not completed successfully"
                        )
                    self._save(session, "DISPATCHED", run_id=reuse_run_id)
                else:
                    self._save(session, "DISPATCH_INTENT")
                    run_id = self._dispatch(sha)
                    self._save(session, "DISPATCHED", run_id=run_id)
            run_id = int(session["run_id"])
            current_run = self._check_run(run_id, sha)
            if STAGES.index(session["stage"]) >= STAGES.index("SUCCEEDED") and (
                current_run.get("status") != "completed"
                or current_run.get("conclusion") != "success"
            ):
                raise PhysicalAutomationError(
                    "Previously successful run is no longer confirmed as successful"
                )
            if STAGES.index(session["stage"]) < STAGES.index("SUCCEEDED"):
                self._wait(run_id, sha)
                self._save(session, "SUCCEEDED")
            if STAGES.index(session["stage"]) < STAGES.index("DOWNLOADED"):
                artifact_root = self._download(run_id, sha)
                self._save(session, "DOWNLOADED", artifact_root=str(artifact_root))
            else:
                artifact_root = self.artifacts_dir / str(run_id)
                self._check_download(artifact_root, run_id, sha)
            if STAGES.index(session["stage"]) < STAGES.index("REPLAYED"):
                evaluation_path = self._replay(run_id, artifact_root)
                self._save(session, "REPLAYED", evaluation_sha256=sha256_file(evaluation_path))
            else:
                evaluation_path = (
                    self.candidate_root
                    / "evaluations"
                    / self._evaluation_id(run_id)
                    / "evaluation.json"
                )
                self._read_evaluation(evaluation_path, run_id)
                if sha256_file(evaluation_path) != session.get("evaluation_sha256"):
                    raise PhysicalAutomationError(
                        "Existing evaluation differs from saved immutable hash"
                    )
            attachment = self._attach(evaluation_path)
            self._save(
                session,
                "ATTACHED",
                learning_path=attachment["learning_path"],
                learning_sha256=sha256_file(Path(attachment["learning_path"])),
            )
            return self._result(session, attachment)

    def _result(self, session: dict[str, Any], attachment: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": "COMPLETE",
            "candidate_id": self.candidate_id,
            "candidate_sha256": self.candidate_hash,
            "published_sha": session["published_sha"],
            "run_id": session["run_id"],
            "run_url": f"https://github.com/{self.c.github_repo}/actions/runs/{session['run_id']}",
            "evaluation_id": self._evaluation_id(int(session["run_id"])),
            "physical_selection": attachment["physical_selection"],
            "learner_next_action": attachment["learner_next_action"],
            "learning_path": attachment["learning_path"],
            "feedback_for_designer": attachment["feedback_for_designer"],
            "session_path": str(self.session_path),
        }
