"""Measured software recovery microbenchmark with explicitly synthetic transports.

No model, EDA executable, GitHub dispatch, or hardware measurement is performed.
The production PhysicalAutomation.run state machine, atomic session persistence,
local verification-report checks, download identity/hash checks, run provenance
checks, and dispatch-intent adoption rules are exercised. Verifier, publication,
transport, replay, and learner attachment are test doubles. Synthetic EDA work
counts are callback invocations, never real EDA runs or physical observations.

The stateless baseline preserves old files for audit but starts each restart in a
fresh local workspace, without its old session, generation checkpoint or reports.
The stateful strategy reconstructs PhysicalAutomation on the existing workspace.
Invalid RTL outcomes are safely rejected, not "repaired" by altering an oracle.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import platform
import subprocess
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agents.context import sha256_file
from agents.designer import DesignerAgent
from agents.inference.client import InferenceError
from agents.inference.policy import InferencePolicy
from agents.physical_automation import (
    GATES,
    WORKFLOW_TITLE,
    PhysicalAutomation,
    PhysicalAutomationConfig,
    PhysicalAutomationError,
)
from agents.schemas import CandidateProposal

FAULTS = (
    "model_failure",
    "output_truncation",
    "compilation_failure",
    "simulation_failure",
    "formal_failure",
    "interrupted_synthesis",
    "interrupted_physical",
    "ambiguous_dispatch",
    "missing_evidence",
    "tampered_evidence",
    "restart_after_download",
)
STRATEGIES = ("stateful", "stateless")
CORRECTNESS_FAILURES = {
    "compilation_failure": "compilation",
    "simulation_failure": "functional_simulation",
    "formal_failure": "formal_equivalence",
}
SYNTHETIC = "SYNTHETIC_RECOVERY_FIXTURE_NOT_HARDWARE_EVIDENCE"


class InjectedInterruption(RuntimeError):
    """A deterministic, single-injection process interruption."""


class SyntheticWorld:
    """Synthetic remote service survives local process/workspace restart."""

    def __init__(self, fault: str):
        self.fault = fault
        self.injected = False
        self.counts: Counter[str] = Counter()
        self.events: list[dict[str, Any]] = []
        self.runs: dict[int, str] = {}

    def record(self, operation: str, **values: Any) -> None:
        self.counts[operation] += 1
        self.events.append({"operation": operation, **values})

    def interrupt(self, fault: str) -> None:
        if self.fault == fault and not self.injected:
            self.injected = True
            self.events.append({"operation": "INJECTED_FAULT", "fault": fault})
            raise InjectedInterruption(fault)


def _json_new(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, sort_keys=True, indent=2, allow_nan=False)
        handle.write("\n")


def _generate(root: Path, world: SyntheticWorld) -> None:
    """Use production bounded truncation classification with a synthetic model."""
    checkpoint = root / "generation.json"
    if checkpoint.is_file():
        if json.loads(checkpoint.read_text()).get("kind") != SYNTHETIC:
            raise ValueError("Changed synthetic generation checkpoint")
        return
    designer = object.__new__(DesignerAgent)
    designer.inference_policy = InferencePolicy(
        max_output_tokens=128,
        schedules={"default": (128,)},
        continue_after_failure=True,
        sha256="a" * 64,
    )
    designer._inference_stage = "rtl_generation"

    def synthetic_chat(**kwargs):
        world.record("model_call")
        if world.fault == "model_failure" and not world.injected:
            world.injected = True
            raise InferenceError("Synthetic network failure", code="SYNTHETIC_MODEL_FAILURE")
        if world.fault == "output_truncation" and not world.injected:
            world.injected = True
            return "module incomplete;", "length"
        return "module verified_counter_12; wire synthetic; endmodule\n", "stop"

    designer._chat_once = synthetic_chat
    text, finish = designer._chat("synthetic system", "synthetic user", 128)
    _json_new(checkpoint, {"kind": SYNTHETIC, "text": text, "finish": finish})


def _configuration(root: Path) -> PhysicalAutomationConfig:
    """Build valid isolated inputs; none are paper benchmark measurements."""
    design = root / "benchmark"
    design.mkdir(parents=True, exist_ok=True)
    files = {
        design / "design.toml": (
            '[design]\nid = "counter_12"\nsource = "synthetic_fault_fixture"\n'
            'source_kind = "open_source"\ntop_module = "verified_counter_12"\n'
            '[files]\nrtl = ["golden.v"]\ntestbenches = ["tb.v"]\n'
            'specification = "spec.txt"\n'
        ),
        design / "golden.v": "module verified_counter_12; endmodule\n",
        design / "tb.v": "module tb; endmodule\n",
        design / "spec.txt": "Synthetic software recovery fixture; not a real RTL task.\n",
        root / "pins.toml": '[source]\ncommit = "synthetic_not_a_real_toolchain"\n',
    }
    for path, text in files.items():
        if not path.exists():
            path.write_text(text, encoding="utf-8")
    baseline = root / "baseline.json"
    if not baseline.exists():
        _json_new(
            baseline,
            {
                "schema_version": "1.0",
                "created_at_utc": "2026-11-17T00:00:00Z",
                "overall_status": "SYNTHETIC_FIXTURE",
                "design": {"id": "counter_12", "top_module": "verified_counter_12"},
                **{
                    field: {}
                    for field in (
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
            },
        )
    attempt = root / "attempts" / "deadbeef0001"
    attempt.mkdir(parents=True, exist_ok=True)
    candidate = attempt / "candidate.v"
    if not candidate.exists():
        candidate.write_text("module verified_counter_12; wire synthetic; endmodule\n")
    proposal_path = attempt / "proposal.json"
    if not proposal_path.exists():
        proposal = CandidateProposal(
            candidate_id="deadbeef0001",
            model="synthetic-model-not-inference",
            reference_module="verified_counter_12",
            reference_rtl=str(design / "golden.v"),
            spec_path=str(design / "spec.txt"),
            baseline_report=str(baseline),
            rtl_path=str(candidate),
            hypothesis="Synthetic recovery workload",
            parent_sha256=sha256_file(design / "golden.v"),
            spec_sha256=sha256_file(design / "spec.txt"),
            baseline_report_sha256=sha256_file(baseline),
            candidate_sha256=sha256_file(candidate),
            finish_reason="stop",
            repair_count=0,
            preflight_status="PASS",
            preflight_error=None,
            validation_errors=[],
            status="GENERATED_PREFLIGHT_PASSED",
        )
        proposal_path.write_text(proposal.model_dump_json(indent=2))
    return PhysicalAutomationConfig(
        repo_root=root,
        proposal=proposal_path,
        manifest=design / "design.toml",
        baseline_report=baseline,
        pins=root / "pins.toml",
        output_dir=attempt.parent,
        artifact_dir=root / "downloads",
        github_repo="synthetic/fixture",
        branch="test/synthetic-recovery",
        campaign_id="synthetic-recovery",
        testbench_top="tb",
        success_marker="SYNTHETIC_ONLY",
        allow_push=True,
        poll_seconds=0.001,
        timeout_seconds=0.1,
    )


class SyntheticAutomation(PhysicalAutomation):
    """Keep production session/dispatch/download checks; fake external work only."""

    def __init__(self, config: PhysicalAutomationConfig, world: SyntheticWorld):
        self.world = world
        super().__init__(config, runner=self._transport, verifier=self._synthetic_verify)

    def _synthetic_verify(self, **kwargs) -> dict[str, Any]:
        record = {
            "kind": SYNTHETIC,
            "status": "PASS",
            "candidate_sha256": self.candidate_hash,
            "golden_sha256": self.golden_hash,
            "testbench_top": self.c.testbench_top,
            "success_marker": self.c.success_marker,
            "stages": {},
        }
        for gate in GATES:
            self.world.record("gate_" + gate)
            if self.world.fault == "interrupted_synthesis" and gate == "generic_synthesis":
                if not self.world.injected:
                    output = Path(kwargs["output_dir"])
                    output.mkdir(parents=True)
                    _json_new(output / "partial.json", {"kind": SYNTHETIC, "interrupted": gate})
                    self.world.interrupt("interrupted_synthesis")
            status = "FAIL" if CORRECTNESS_FAILURES.get(self.world.fault) == gate else "PASS"
            record["stages"][gate] = {"status": status}
            if status == "FAIL":
                record["status"] = "FAIL"
                break
        _json_new(Path(kwargs["output_dir"]) / "verification.json", record)
        return record

    def _publish(self, **kwargs) -> str:
        self.world.record("publication")
        return "b" * 40

    def _wait(self, run_id: int, sha: str) -> None:
        self.world.record("wait")
        self.world.interrupt("interrupted_physical")
        return super()._wait(run_id, sha)

    def _transport(self, args, **kwargs):
        if args[:3] == ["gh", "workflow", "run"]:
            run_id = 1000 + len(self.world.runs)
            self.world.runs[run_id] = "b" * 40
            self.world.record("physical_dispatch", run_id=run_id)
            self.world.interrupt("ambiguous_dispatch")
            return subprocess.CompletedProcess(
                args, 0, f"https://github.com/synthetic/fixture/actions/runs/{run_id}", ""
            )
        if args[:3] == ["gh", "run", "view"]:
            run_id = int(args[3])
            self.world.record("run_provenance_check", run_id=run_id)
            return subprocess.CompletedProcess(
                args,
                0,
                json.dumps(
                    {
                        "headSha": self.world.runs[run_id],
                        "headBranch": self.c.branch,
                        "workflowName": WORKFLOW_TITLE,
                        "status": "completed",
                        "conclusion": "success",
                        "url": f"https://github.com/synthetic/fixture/actions/runs/{run_id}",
                    }
                ),
                "",
            )
        if args[:3] == ["gh", "run", "download"]:
            run_id = int(args[3])
            self.world.record("download", run_id=run_id)
            dest = Path(args[args.index("-D") + 1])
            evidence = dest / "physical-evidence"
            inp = {
                "kind": SYNTHETIC,
                "candidate_rtl_sha256": self.candidate_hash,
                "candidate_path": self.published_path,
            }
            verification = {
                "kind": SYNTHETIC,
                "candidate_sha256": self.candidate_hash,
                "candidate_path": self.published_path,
            }
            _json_new(evidence / "inputs.json", inp)
            _json_new(evidence / "verification" / "verification.json", verification)
            _json_new(
                evidence / "comparison.json",
                {
                    "kind": SYNTHETIC,
                    "status": "PASS",
                    "run_id": str(run_id),
                    "repo_commit": self.world.runs[run_id],
                    "candidate_rtl_sha256": self.candidate_hash,
                    "golden_rtl_sha256": self.golden_hash,
                    "candidate_path": self.published_path,
                    "manifest_sha256": sha256_file(evidence / "inputs.json"),
                    "verification_sha256": sha256_file(
                        evidence / "verification" / "verification.json"
                    ),
                },
            )
            for label in ("baseline", "candidate"):
                _json_new(
                    dest
                    / "OpenROAD-flow-scripts"
                    / "flow"
                    / "logs"
                    / "sky130hd"
                    / f"counter_12_{label}"
                    / "base"
                    / "6_report.json",
                    {"kind": SYNTHETIC},
                )
            return subprocess.CompletedProcess(args, 0, "", "")
        raise AssertionError(f"Unapproved external command in synthetic experiment: {args}")

    def _replay(self, run_id: int, root: Path) -> Path:
        self.world.record("replay")
        self.world.interrupt("restart_after_download")
        path = self.candidate_root / "evaluations" / self._evaluation_id(run_id) / "evaluation.json"
        _json_new(path, {"kind": SYNTHETIC, "run_id": run_id})
        return path

    def _read_evaluation(self, path: Path, run_id: int):
        # Deliberately NOT a real EvaluationResult or formal/PPA certificate.
        if path.is_symlink() or not path.is_file():
            raise PhysicalAutomationError("Missing synthetic immutable evaluation")
        if json.loads(path.read_text()) != {"kind": SYNTHETIC, "run_id": run_id}:
            raise PhysicalAutomationError("Synthetic evaluation changed")
        return None

    def _attach(self, path: Path) -> dict[str, Any]:
        self.world.record("attachment")
        learning = self.candidate_root / "synthetic-learning.json"
        if not learning.exists():
            _json_new(learning, {"kind": SYNTHETIC})
        return {
            "learning_path": str(learning),
            "physical_selection": "NO_GAIN",
            "learner_next_action": "SYNTHETIC_ONLY",
            "feedback_for_designer": "SYNTHETIC_ONLY",
        }


def _checkpoint(automation: SyntheticAutomation | None) -> dict[str, Any] | None:
    if automation is None or not automation.session_path.is_file():
        return None
    session = json.loads(automation.session_path.read_text())
    return {
        name: session[name]
        for name in (
            "stage",
            "run_id",
            "input_digest",
            "verification_sha256",
            "evaluation_sha256",
            "learning_sha256",
        )
        if name in session
    }


def run_case(fault: str, strategy: str, root: Path, *, repetition: int = 1) -> dict[str, Any]:
    """One deterministic injection and one recovery, preserving both episode traces."""
    if fault not in FAULTS or strategy not in STRATEGIES:
        raise ValueError("Unknown fault or recovery strategy")
    world = SyntheticWorld(fault)
    first = root / "episode-1"
    first.mkdir(parents=True, exist_ok=False)
    initial_error = None
    auto = None
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            _generate(first, world)
            auto = SyntheticAutomation(_configuration(first), world)
            auto.run()
            if fault in {"missing_evidence", "tampered_evidence"}:
                source = auto.artifacts_dir / "1000" / "physical-evidence" / "inputs.json"
                if fault == "missing_evidence":
                    source.unlink()
                else:
                    source.write_text(json.dumps({"kind": SYNTHETIC, "tampered": True}))
                world.injected = True
                initial_error = "INJECTED_EVIDENCE_CORRUPTION"
            elif fault not in CORRECTNESS_FAILURES:
                raise AssertionError("Fault was not injected")
        except (InjectedInterruption, PhysicalAutomationError, InferenceError) as exc:
            initial_error = str(exc)
    counts_before = dict(world.counts)
    session_before = _checkpoint(auto)
    if strategy == "stateless":
        resumed_root = root / "episode-2"
        resumed_root.mkdir()
    else:
        resumed_root = first
    started = time.perf_counter()
    completed = False
    error = None
    integrity = "VALIDATED"
    terminal = "BLOCKED"
    adoption = False
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            _generate(resumed_root, world)
            resumed = SyntheticAutomation(_configuration(resumed_root), world)
            if fault == "ambiguous_dispatch" and strategy == "stateful":
                # Verify automatic resume refuses a duplicate dispatch before
                # explicitly adopting the fixture's exact known remote run ID.
                try:
                    resumed.run()
                except PhysicalAutomationError as exc:
                    if "adopt-run-id" not in str(exc):
                        raise
                    adoption = True
                else:
                    raise AssertionError("Ambiguous dispatch was silently retried")
                resumed.run(adopt_run_id=1000)
            else:
                resumed.run()
            completed = True
            terminal = "COMPLETE_SYNTHETIC_WORKLOAD"
            if fault in {"missing_evidence", "tampered_evidence"} and strategy == "stateless":
                integrity = "NEW_EVIDENCE_AFTER_DISCARD"
        except PhysicalAutomationError as exc:
            error = str(exc)
            if fault in CORRECTNESS_FAILURES:
                completed = True
                terminal = "CORRECTNESS_REJECTED"
            elif fault == "missing_evidence":
                integrity = "REJECTED_MISSING"
            elif fault == "tampered_evidence":
                integrity = "REJECTED_TAMPERED"
            elif fault == "interrupted_synthesis":
                terminal = "BLOCKED_PARTIAL_EVIDENCE"
    wall = time.perf_counter() - started
    repeated_local = sum(max(0, world.counts["gate_" + gate] - 1) for gate in GATES)
    repeated_physical = max(0, world.counts["physical_dispatch"] - 1)

    def safe_error(value: str | None) -> str | None:
        if value is None:
            return None
        return value.replace(str(root.resolve()), "<workspace>").replace(str(root), "<workspace>")

    return {
        "fault": fault,
        "strategy": strategy,
        "repetition": repetition,
        "synthetic": True,
        "completion": completed,
        "terminal_status": terminal,
        "fault_injected": world.injected or fault in CORRECTNESS_FAILURES,
        "duplicated_eda_work": repeated_local + repeated_physical,
        "duplicated_local_gate_calls": repeated_local,
        "duplicated_physical_dispatches": repeated_physical,
        "recovery_wall_seconds": wall,
        "wasted_calls": max(0, world.counts["model_call"] - 1),
        "evidence_integrity": integrity,
        "explicit_adoption_required": adoption,
        "initial_error": safe_error(initial_error),
        "recovery_error": safe_error(error),
        "checkpoint_before_recovery": session_before,
        "checkpoint_after_recovery": _checkpoint(resumed),
        "observed_counts_before_recovery": counts_before,
        "observed_counts": dict(world.counts),
        "event_trace": world.events,
        "real_model_calls": 0,
        "real_eda_runs": 0,
        "real_physical_runs": 0,
    }


def run_experiment(output: Path, *, repetitions: int = 3) -> dict[str, Any]:
    if not 1 <= repetitions <= 100:
        raise ValueError("repetitions must be in [1,100]")
    if output.exists():
        raise FileExistsError("Recovery evidence is immutable; choose a new output file")
    rows = []
    with tempfile.TemporaryDirectory(prefix="rtlrecipe-synthetic-recovery-") as temporary:
        for repetition in range(1, repetitions + 1):
            for fault in FAULTS:
                for strategy in STRATEGIES:
                    rows.append(
                        run_case(
                            fault,
                            strategy,
                            Path(temporary) / f"{repetition}-{fault}-{strategy}",
                            repetition=repetition,
                        )
                    )
    repo = Path(__file__).resolve().parents[1]
    paths = (
        "research/recovery_experiment.py",
        "agents/physical_automation.py",
        "agents/designer.py",
        "agents/inference/policy.py",
    )
    record = {
        "schema_version": "1.0",
        "kind": "SYNTHETIC_RECOVERY_MICROBENCHMARK",
        "synthetic": True,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_hashes": {name: sha256_file(repo / name) for name in paths},
        "python": platform.python_version(),
        "repetitions": repetitions,
        "statistical_unit": "deterministic fault case; repetitions measure software timing only",
        "source_methods_exercised": [
            "DesignerAgent._chat",
            "PhysicalAutomation.run",
            "PhysicalAutomation._save",
            "PhysicalAutomation._read_session",
            "PhysicalAutomation._verify_local",
            "PhysicalAutomation._dispatch",
            "PhysicalAutomation._check_run",
            "PhysicalAutomation._download",
            "PhysicalAutomation._check_download",
        ],
        "limitations": [
            "Synthetic model/verifier/transport/publication/replay/learner callbacks; no actual RTL verification or PPA",
            "Measured elapsed durations cover local Python/filesystem recovery, not EDA or remote latency",
            "Stateful partial verification folders remain blocked to prevent overwriting incomplete evidence",
            "Correctness failures are safe terminal rejections; completion does not mean an optimized candidate",
            "Stateless baseline starts a fresh local workspace; old evidence remains preserved for the audit",
            "No model token usage or monetary cost is measured or imputed",
        ],
        "rows": rows,
    }
    _json_new(output, record)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=3)
    args = parser.parse_args()
    result = run_experiment(args.output, repetitions=args.repetitions)
    print(
        json.dumps(
            {
                "kind": result["kind"],
                "cases": len(result["rows"]),
                "completed_or_safely_rejected": sum(r["completion"] for r in result["rows"]),
                "output": str(args.output),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
