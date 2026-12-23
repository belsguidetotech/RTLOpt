"""Opt-in, resumable GitHub Actions physical-PPA orchestration.

A DESIGNER proposal is not trusted. Candidate bytes are checked against the
frozen baseline and re-verified locally before publication. Publication uses an
isolated temporary Git worktree: the user's checkout and dirty files are never
staged or committed. Only an explicitly named test/automation branch is pushed.

GitHub run provenance is checked against the structured worker result.
Results-only evidence is not independent replay and cannot authorize promotion.
"""

import fcntl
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
from agents.context import load_design_context, optimization_target, sha256_file
from agents.physical_selection import classify_worker_result
from agents.schemas import EvaluationPolicy
from rtlbaseline.config import load_design
from rtlbaseline.native_expansion import EXPANSION_LOCK, expansion_row
from rtlbaseline.native_pilot import LOCK, MANIFEST
from scripts.physical.ppa_report import parse_log, retry_run_status, validate
from scripts.physical.verify_candidate import GATES, validate_design_contract, verify_candidate

GENERIC_WORKFLOW = "rtlrecipe-candidate-ppa.yml"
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
    "RESULTS_COLLECTED",
)


class PhysicalAutomationError(RuntimeError):
    """No evidence can be promoted because an orchestration invariant failed."""


class PhysicalRunFailed(PhysicalAutomationError):
    """The authenticated routed job reached a terminal unsuccessful conclusion."""

    def __init__(self, run: dict[str, Any]) -> None:
        super().__init__(f"GitHub Actions run concluded {run.get('conclusion')}; no promotion")
        self.run = run


@dataclass(frozen=True)
class PhysicalAutomationConfig:
    repo_root: Path
    proposal: Path
    manifest: Path
    baseline_report: Path
    pins: Path
    output_dir: Path
    github_repo: str
    branch: str
    campaign_id: str
    testbench_top: str
    success_marker: str
    liberty: Path | None = None
    poll_seconds: float = 20.0
    timeout_seconds: float = 7200.0
    allow_push: bool = False
    create_branch: bool = False


class PhysicalAutomation:
    """One candidate, one pinned GitHub run, one immutable worker result."""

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
        if config.poll_seconds <= 0 or config.timeout_seconds <= 0:
            raise PhysicalAutomationError("Polling interval and timeout must be positive")
        self.repo = config.repo_root.resolve(strict=True)
        self.manifest = config.manifest.resolve(strict=True)
        self.baseline = config.baseline_report.resolve(strict=True)
        self.pins = config.pins.resolve(strict=True)
        self.proposal = config.proposal.resolve(strict=True)
        self.output_dir = config.output_dir.resolve()
        self.liberty = config.liberty.resolve(strict=True) if config.liberty else None
        self.context = load_design_context(self.manifest, self.baseline)
        if self.context.source_kind != "open_source":
            raise PhysicalAutomationError("Hosted physical publication requires public RTL")
        validate_design_contract(self.repo, manifest_path=self.manifest, pins_file=self.pins)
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
        self.golden_hash = optimization_target(self.context).sha256
        self.candidate_id = request.candidate.candidate_id
        publish_prefix = self.context.design_id
        if not re.fullmatch(r"[A-Za-z0-9_]+", publish_prefix):
            raise PhysicalAutomationError("Unsafe design identifier for physical publication")
        self.published_path = f"physical/candidates/{publish_prefix}_{self.candidate_id}.v"
        self.folder = self.candidate_root / "physical_automation" / config.campaign_id
        self.session_path = self.folder / "session.json"
        self.lock_path = self.folder / "session.lock"
        code_relpaths = (
            "agents/physical_automation.py",
            "scripts/physical/ppa_report.py",
            "agents/run_campaign.py",
            "agents/physical_selection.py",
            "agents/coordinator.py",
            "agents/evaluation_engine.py",
            "agents/learning_engine.py",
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
            "workflow_sha256": sha256_file(self.repo / ".github" / "workflows" / GENERIC_WORKFLOW)
            if (self.repo / ".github" / "workflows" / GENERIC_WORKFLOW).is_file()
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
            "workflow": GENERIC_WORKFLOW,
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
            args,
            cwd=str(cwd or self.repo),
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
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
        with self.lock_path.open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise PhysicalAutomationError("Physical session already locked") from exc
            yield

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
            kwargs.update(manifest_path=self.manifest, pins_file=self.pins)
            record = self._verifier(**kwargs)
        if (
            record.get("status") != "PASS"
            or record.get("candidate_sha256") != self.candidate_hash
            or record.get("golden_sha256") != self.golden_hash
            or record.get("testbench_top") != self.c.testbench_top
            or record.get("success_marker") != self.c.success_marker
            or any(record.get("stages", {}).get(g, {}).get("status") != "PASS" for g in GATES)
            or record.get("manifest_sha256") != sha256_file(self.manifest)
            or record.get("pins_sha256") != sha256_file(self.pins)
            or record.get("design_id") != self.context.design_id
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
        design = load_design(self.manifest)
        remote_inputs.extend(path for path, _ in design.testbench_dependencies)
        if design.bundle is not None:
            remote_inputs.extend(design.bundle.base / name for name, _ in design.bundle.pins)
        # All revised stage files import this helper, including standalone paths.
        remote_inputs.append(self.repo / "rtlbaseline/sv_bundle.py")
        remote_inputs.append(self.repo / "rtlbaseline/native_pilot.py")
        if self.manifest.name == MANIFEST:
            remote_inputs.append(self.repo / LOCK)
        remote_inputs.append(self.repo / "rtlbaseline/native_expansion.py")
        expansion = expansion_row(self.manifest, self.repo)
        if expansion is not None:
            remote_inputs.extend(
                self.repo / name
                for name in (
                    EXPANSION_LOCK,
                    "datasets/rtlrecipe_v1/RTLLM-LICENSE",
                    *expansion["frozen"],
                )
            )
        if pins["physical"].get("profile") == "multi_clock":
            remote_inputs.extend(
                self.repo / name for name in ("scripts/physical/cdc_post_route.tcl",)
            )
        if self.context.specification is not None:
            remote_inputs.append(Path(self.context.specification.path))
        if self.context.constraints is not None:
            remote_inputs.append(Path(self.context.constraints.path))
        for name in ("config", "constraints"):
            path = pins.get("design", {}).get(name)
            if not isinstance(path, str) or not path:
                raise PhysicalAutomationError(f"Physical pins omit the design {name} path")
            remote_inputs.append((self.repo / path).resolve(strict=True))
        remote_inputs.append(self.repo / ".github" / "workflows" / GENERIC_WORKFLOW)
        # The remote worker must run exactly the local reviewed verifier and
        # physically pinned parser; a stale test branch is not acceptable.
        for name in (
            ".python-version",
            "pyproject.toml",
            "uv.lock",
            "agents/candidate_validation.py",
            "agents/context.py",
            "agents/schemas.py",
            "rtlbaseline/config.py",
            "rtlbaseline/oracle_dependencies.py",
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
            remote_sha = self._cmd(["git", "rev-parse", "HEAD"])
        else:
            remote_sha = output.split()[0]
            self._cmd(["git", "fetch", "--no-tags", "origin", remote_ref])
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
                    if not output:
                        self._cmd(["git", "push", "origin", f"HEAD:{remote_ref}"], cwd=checkout)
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
            GENERIC_WORKFLOW,
            "--repo",
            self.c.github_repo,
            "--ref",
            self.c.branch,
            "-f",
            f"candidate_rtl={self.published_path}",
        ]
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
        print(
            f"[RTLOpt physical] Dispatch returned GitHub run {run_id}",
            file=sys.stderr,
            flush=True,
        )
        self._check_run(run_id, sha)
        return run_id

    def _read_run_status(self, run_id: int, args: list[str]) -> dict[str, Any]:
        return retry_run_status(
            lambda: self._json_cmd(args),
            run_id,
            PhysicalAutomationError,
            sleep=self._sleep,
        )

    def _check_run(self, run_id: int, sha: str) -> dict[str, Any]:
        result = self._read_run_status(
            run_id,
            [
                "gh",
                "run",
                "view",
                str(run_id),
                "--repo",
                self.c.github_repo,
                "--json",
                "status,conclusion,headSha,headBranch,url,workflowName",
            ],
        )
        if result.get("headSha") != sha or result.get("headBranch") != self.c.branch:
            raise PhysicalAutomationError(
                "GitHub run provenance mismatches pushed candidate commit"
            )
        if result.get("workflowName") != GENERIC_WORKFLOW_TITLE:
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
                    raise PhysicalRunFailed(run)
                return
            if self._clock() >= deadline:
                raise PhysicalAutomationError(f"GitHub run {run_id} timed out; resume later")
            print(
                f"[RTLOpt physical] GitHub run {run_id}: {run.get('status')}",
                file=sys.stderr,
                flush=True,
            )
            self._sleep(min(self.c.poll_seconds, max(0, deadline - self._clock())))

    def _collect(self, run_id: int, sha: str, session: dict[str, Any]) -> dict[str, Any]:
        endpoint = f"repos/{self.c.github_repo}/actions/runs/{run_id}"
        run = self._read_run_status(run_id, ["gh", "api", endpoint])
        if (
            run.get("head_sha") != sha
            or run.get("head_branch") != self.c.branch
            or run.get("path") != f".github/workflows/{GENERIC_WORKFLOW}"
            or run.get("event") != "workflow_dispatch"
            or run.get("status") != "completed"
            or run.get("conclusion") != "success"
        ):
            raise PhysicalAutomationError("Physical run identity or status mismatch")
        attempt = run["run_attempt"]
        pins = tomllib.loads(self.pins.read_text())
        expected = {
            "run_id": str(run_id),
            "run_attempt": attempt,
            "repo_commit": sha,
            "candidate_path": self.published_path,
            "candidate_rtl_sha256": self.candidate_hash,
            "golden_rtl_sha256": self.golden_hash,
            "design_id": self.context.design_id,
            "design_manifest_sha256": sha256_file(self.manifest),
            "pins_sha256": sha256_file(self.pins),
            "physical_profile": pins["physical"].get("profile", "single_clock"),
            "orfs_commit": pins["source"]["commit"],
            "container_image": pins["container"]["image"],
            "testbench_top": self.c.testbench_top,
            "success_marker": self.c.success_marker,
        }
        path = self.folder / "ppa_results.json"
        if path.is_symlink():
            raise PhysicalAutomationError("PPA result symlink refused")
        if session["stage"] == "RESULTS_COLLECTED":
            if sha256_file(path) != session.get("result_sha256"):
                raise PhysicalAutomationError("Saved PPA result changed")
            result = validate(json.loads(path.read_text()), expected)
        else:
            log = self._cmd(
                [
                    "gh",
                    "run",
                    "view",
                    str(run_id),
                    "--repo",
                    self.c.github_repo,
                    "--attempt",
                    str(attempt),
                    "--log",
                ]
            )
            result = validate(parse_log(log), expected)
            current = self._read_run_status(run_id, ["gh", "api", endpoint])
            if current != run and any(
                current.get(k) != run.get(k)
                for k in (
                    "run_attempt",
                    "head_sha",
                    "head_branch",
                    "status",
                    "conclusion",
                    "path",
                    "event",
                )
            ):
                raise PhysicalAutomationError("Run changed during result collection")
            if path.exists():
                if json.loads(path.read_text()) != result:
                    raise PhysicalAutomationError("Existing PPA result differs from worker log")
            else:
                with path.open("x", encoding="utf-8") as stream:
                    json.dump(result, stream, indent=2, allow_nan=False)
                    stream.write("\n")
            self._save(
                session,
                "RESULTS_COLLECTED",
                result_sha256=sha256_file(path),
                run_attempt=attempt,
                physical_selection=classify_worker_result(result),
            )
        return {
            "status": "COMPLETE",
            "candidate_id": self.candidate_id,
            "run_id": run_id,
            "run_attempt": attempt,
            "published_sha": sha,
            "result_path": str(path),
            "result_sha256": sha256_file(path),
            "physical_selection": classify_worker_result(result),
            "session_path": str(self.session_path),
        }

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
            if session.get("terminal_run") is not None:
                raise PhysicalRunFailed(session["terminal_run"])
            self._verify_local(session)
            if STAGES.index(session["stage"]) < STAGES.index("PUBLISHED"):
                published_sha = self._publish(reuse_only=reuse_run_id is not None)
                self._save(session, "PUBLISHED", published_sha=published_sha)
            sha = session["published_sha"]
            if session["stage"] == "DISPATCH_INTENT":
                if adopt_run_id is None:
                    raise PhysicalAutomationError(
                        "Dispatch may have succeeded before a crash; use --physical-adopt-run-id after confirming the exact GitHub run"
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
                try:
                    self._wait(run_id, sha)
                except PhysicalRunFailed as exc:
                    self._save(session, "DISPATCHED", terminal_run=exc.run)
                    raise
                self._save(session, "SUCCEEDED")
            return self._collect(run_id, sha, session)
