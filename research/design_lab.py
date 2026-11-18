"""One-design RTLRecipe entry point: immutable baseline, agents, and evidence exports.

This is an exploratory design-onboarding workflow, NOT a prospective DAC trial
executor. It never fabricates results for unimplemented checks and never runs
model inference unless the operator explicitly enables it.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import yaml

from agents.context import sha256_file
from agents.physical_selection import classify_physical_evaluation
from agents.schemas import CandidateProposal, EvaluationResult, LearningRecord
from research.offline_reference_baselines import BENCHES
from rtlbaseline.config import load_design
from rtlbaseline.runner import run_baseline

REPO = Path(__file__).resolve().parents[1]
PROTOCOL = REPO / "research/protocols/rtlrecipe_8families_14checks.yaml"
PHYSICAL_PINS = {
    "counter_12": "configs/toolchains/openroad_orfs.toml",
    "rtlopt_mac": "configs/toolchains/rtlopt_mac_orfs.toml",
    "rtlopt_alu64": "configs/toolchains/rtlopt_alu64_orfs.toml",
    "rtlopt_fsm": "configs/toolchains/rtlopt_fsm_orfs.toml",
}


def _write(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(obj, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")


def _allowed(path: Path) -> Path:
    resolved = path.resolve(strict=True)
    if (
        not resolved.is_file()
        or path.is_symlink()
        or not any(
            resolved.is_relative_to(REPO / folder) for folder in ("benchmarks", "submissions")
        )
    ):
        raise ValueError("Manifest must be a committed file in benchmarks/ or submissions/")
    return resolved


def _config(manifest: Path) -> dict:
    design = load_design(manifest)
    with manifest.open("rb") as stream:
        raw = tomllib.load(stream)
    verification = raw.get("verification", {})
    if not isinstance(verification, dict):
        raise ValueError("verification must be a TOML table")
    default = BENCHES.get(design.design_id)
    tb = verification.get("testbench_top", default[0] if default else None)
    marker = verification.get("success_marker", default[1] if default else None)
    if not isinstance(tb, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", tb):
        raise ValueError("Set [verification].testbench_top for the frozen self-checking testbench")
    if not isinstance(marker, str) or not marker.strip() or len(marker) > 256:
        raise ValueError("Set [verification].success_marker to the testbench pass marker")
    if len(design.testbenches) != 1 or design.specification is None:
        raise ValueError("A specification and exactly one self-checking testbench are required")
    pins = verification.get("physical_pins", PHYSICAL_PINS.get(design.design_id))
    if pins is not None:
        if not isinstance(pins, str) or Path(pins).is_absolute():
            raise ValueError("Physical pins must be a repository-relative TOML path")
        pp = (REPO / pins).resolve()
        if not pp.is_relative_to(REPO / "configs/toolchains") or not pp.is_file():
            raise ValueError("Physical pins must exist under configs/toolchains/")
    else:
        pp = None
    files = [
        design.manifest_path,
        *design.rtl_files,
        design.specification,
        *design.testbenches,
        *([design.constraints] if design.constraints else []),
        *([design.workload] if design.workload else []),
        *([pp] if pp else []),
    ]
    return {
        "design_id": design.design_id,
        "top_module": design.top_module,
        "manifest": str(design.manifest_path),
        "testbench_top": tb,
        "success_marker": marker,
        "constraints_provided": design.constraints is not None,
        "physical_pins": str(pp) if pp else None,
        "files": {str(path): sha256_file(path) for path in files},
    }


def prepare(manifest: Path, run_dir: Path) -> None:
    identity = _config(_allowed(manifest))
    run_dir = run_dir.resolve()
    if run_dir.is_relative_to(REPO / "benchmarks") or run_dir.is_relative_to(REPO / "submissions"):
        raise ValueError("Evidence must not overwrite the design input")
    run_dir.mkdir(parents=True, exist_ok=False)
    _write(run_dir / "input.json", identity)
    report, path = run_baseline(
        identity["manifest"],
        testbench_top=identity["testbench_top"],
        success_marker=identity["success_marker"],
        output_dir=run_dir / "baseline",
    )
    status = [
        report[key]["status"]
        for key in ("compilation", "functional_validation", "generic_synthesis")
    ]
    _write(
        run_dir / "baseline_admission.json",
        {
            "status": "PASS" if status == ["PASS"] * 3 else "FAIL",
            "stages": status,
            "report": str(path),
            "report_sha256": sha256_file(path),
        },
    )
    if any(item != "PASS" for item in status):
        raise RuntimeError(f"Golden baseline did not pass compile/simulation/synthesis: {status}")


def _verified_baseline_admission(run_dir: Path) -> dict:
    """Fail closed when the frozen baseline report or admission receipt changed."""
    admission_path = run_dir / "baseline_admission.json"
    report_path = run_dir / "baseline" / "baseline_report.json"
    if (
        not admission_path.is_file()
        or admission_path.is_symlink()
        or not report_path.is_file()
        or report_path.is_symlink()
    ):
        raise ValueError("Missing trusted baseline admission or baseline report")
    admission = json.loads(admission_path.read_text(encoding="utf-8"))
    if admission.get("status") != "PASS":
        raise ValueError("Cannot optimize an unverified golden baseline")
    if admission.get("report") != str(report_path.resolve()) or admission.get(
        "report_sha256"
    ) != sha256_file(report_path):
        raise ValueError("Frozen baseline report hash/path mismatch")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    statuses = [
        report.get(key, {}).get("status")
        for key in ("compilation", "functional_validation", "generic_synthesis")
    ]
    if statuses != ["PASS"] * 3:
        raise ValueError("Stored baseline report no longer passes mandatory golden gates")
    return admission


def execute(
    run_dir: Path,
    max_iterations: int,
    mode: str,
    learner_mode: str,
    physical_branch: str | None,
    physical_approved: bool,
    physical_create_branch: bool = False,
) -> int:
    run_dir = run_dir.resolve(strict=True)
    identity = json.loads((run_dir / "input.json").read_text())
    _verified_baseline_admission(run_dir)
    if any(
        not Path(p).is_file() or sha256_file(Path(p)) != h for p, h in identity["files"].items()
    ):
        raise ValueError("Frozen design/spec/testbench/constraints/pins changed")
    if not 1 <= max_iterations <= 5:
        raise ValueError("Exploratory run permits 1 to 5 attempts")
    if mode not in {"none", "local", "physical"} or learner_mode not in {
        "deterministic",
        "reflective",
    }:
        raise ValueError("Invalid feedback or Learner mode")
    if mode == "physical":
        if not physical_approved or not identity["physical_pins"]:
            raise ValueError("Physical work needs explicit approval and pinned ORFS configuration")
        if not physical_branch or not re.fullmatch(
            r"physical/[A-Za-z0-9._/-]{1,110}", physical_branch
        ):
            raise ValueError("Physical branch must be a pre-existing physical/... branch")
        if ".." in physical_branch or "//" in physical_branch:
            raise ValueError("Invalid physical branch")
        if physical_create_branch and not physical_branch.startswith("physical/"):
            raise ValueError("Auto-created branches must live under physical/")
        if not shutil.which("gh"):
            raise ValueError("Physical automation requires GitHub CLI")
    elif physical_approved or physical_branch or physical_create_branch:
        raise ValueError("Physical branch/approval can only be used in physical feedback mode")
    if not __import__("os").environ.get("RTLOPT_LLM_API_KEY"):
        raise ValueError("Missing RTLOPT_LLM_API_KEY; no paid inference was started")
    if learner_mode == "reflective" and mode == "none":
        raise ValueError("Reflective Learner needs local or physical feedback")
    if learner_mode == "reflective" and not __import__("os").environ.get("RTLOPT_LEARNER_API_KEY"):
        raise ValueError("Missing RTLOPT_LEARNER_API_KEY")
    command = [
        sys.executable,
        "-m",
        "agents.run_campaign",
        "--manifest",
        identity["manifest"],
        "--baseline-report",
        str(run_dir / "baseline/baseline_report.json"),
        "--output-dir",
        str(run_dir / "campaign"),
        "--testbench-top",
        identity["testbench_top"],
        "--success-marker",
        identity["success_marker"],
        "--campaign-id",
        "design-lab",
        "--max-iterations",
        str(max_iterations),
        "--feedback-mode",
        mode,
        "--learner-mode",
        learner_mode,
        "--reject-cosmetic-duplicates",
    ]
    if mode == "physical":
        command.extend(
            [
                "--physical-auto",
                "--physical-allow-git-push",
                "--physical-github-repo",
                "belsguidetotech/RTLOpt",
                "--physical-branch",
                physical_branch,
                "--physical-pins",
                identity["physical_pins"],
                "--physical-workflow",
                "rtlrecipe-candidate-ppa.yml",
                "--physical-artifact-dir",
                str(run_dir / "physical"),
            ]
        )
    if physical_create_branch:
        command.append("--physical-create-branch")
    command.extend(["--fail-on-inference-failure", "--execute"])
    completed = subprocess.run(command, cwd=REPO, check=False)
    _write(
        run_dir / "agent_exit.json",
        {
            "returncode": completed.returncode,
            "mode": mode,
            "learner_mode": learner_mode,
            "iterations_ceiling": max_iterations,
        },
    )
    return completed.returncode


def _stage(record: dict, stage: str) -> tuple[str, str]:
    state = record.get("stages", {}).get(stage) or {}
    outcome = state.get("status", "NOT_RUN")
    mapped = {
        "PASS": "PASS",
        "FAIL": "FAIL",
        "NOT_RUN": "NOT_RUN",
        "ERROR": "UNAVAILABLE",
        "TIMEOUT": "UNAVAILABLE",
        "INCONCLUSIVE": "UNAVAILABLE",
    }
    return mapped.get(outcome, "UNAVAILABLE"), str(state.get("reason") or outcome)


def _checks(record: dict | None, has_constraints: bool) -> dict[str, tuple[str, str]]:
    if record is None:
        return {}
    stages = record.get("stages") or {}
    formal = record.get("formal_equivalence") or {}
    formal_state = formal.get("status", "NOT_RUN")
    formal_check = (
        "PASS"
        if formal_state == "PROVED"
        else "FAIL"
        if formal_state == "FAIL"
        else "NOT_RUN"
        if formal_state == "NOT_RUN"
        else "UNAVAILABLE"
    )
    baseline_ok, _ = _stage(record, "input_validation")
    checks = {
        "T1.C1": (
            baseline_ok if has_constraints else "UNAVAILABLE",
            "Frozen interface and inputs"
            if has_constraints
            else "No explicit constraint file in design manifest",
        ),
        "T2.C2": _stage(record, "compilation"),
        "T2.C3": (
            "UNAVAILABLE",
            "Separate structural lint report is not attached to this campaign",
        ),
        "T3.C4": _stage(record, "functional_simulation"),
        "T3.C5": ("UNAVAILABLE", "Dedicated assertions and coverage are not configured"),
        "T4.C6": (formal_check, str(formal.get("reason") or formal_state)),
        "T5.C7": _stage(record, "generic_synthesis"),
        "T5.C8": _stage(record, "technology_mapping")
        if "technology_mapping" in stages
        else ("UNAVAILABLE", "No matched Liberty mapping run"),
        "T6.C9": ("NOT_RUN", "No matched post-route timing evidence"),
        "T6.C10": ("UNAVAILABLE", "Routed completion does not prove explicit DRC"),
        "T7.C11": ("NOT_RUN", "No matched power estimate"),
        "T7.C12": ("UNAVAILABLE", "No activity window and operation count; power is not energy"),
        "T8.C13": ("UNAVAILABLE", "Full model/EDA/resource budget audit is not attached"),
        "T8.C14": ("NOT_RUN", "No independently verified physical improvement classification"),
    }
    physical = stages.get("physical_ppa") or {}
    metrics = record.get("metrics") or {}
    if physical.get("status") == "PASS":
        wns = metrics.get("setup_wns_ns") or {}
        if wns.get("status") == "MEASURED" and isinstance(wns.get("value"), (float, int)):
            checks["T6.C9"] = (
                "PASS" if wns["value"] >= 0 else "FAIL",
                f"Observed routed setup WNS: {wns['value']} ns",
            )
        power = metrics.get("power_mw") or {}
        if power.get("status") == "MEASURED" and isinstance(power.get("value"), (float, int)):
            checks["T7.C11"] = (
                "PASS",
                "Paired routed power estimate recorded; check analysis activity basis",
            )
        if formal_state == "PROVED":
            try:
                selection = classify_physical_evaluation(EvaluationResult.model_validate(record))
                checks["T8.C14"] = (
                    "PASS"
                    if selection.status == "IMPROVEMENT"
                    else "FAIL"
                    if selection.status in {"NO_GAIN", "TRADEOFF"}
                    else "UNAVAILABLE",
                    f"Independently evaluated classification: {selection.status}",
                )
            except (ValueError, TypeError, KeyError) as exc:
                checks["T8.C14"] = ("UNAVAILABLE", f"Cannot validate physical selection: {exc}")
    return checks


def _physical_summary(record: dict | None) -> dict:
    """Only a replayed eligible physical Evaluator can claim a routed gain."""
    if record is None:
        return {"status": "NOT_RUN", "classification": "NOT_RUN", "metrics": {}}
    stage = (record.get("stages") or {}).get("physical_ppa") or {}
    status = stage.get("status", "NOT_RUN")
    if status != "PASS":
        return {"status": status, "classification": "NOT_RUN", "metrics": {}}
    selection = classify_physical_evaluation(EvaluationResult.model_validate(record))
    measured = {}
    comparisons = (record.get("ppa_comparison") or {}).get("metrics") or {}
    for name, metric in sorted(comparisons.items()):
        if metric.get("status") == "COMPARABLE":
            measured[name] = {
                "baseline": metric["baseline"]["value"],
                "candidate": metric["candidate"]["value"],
                "unit": metric["candidate"]["unit"],
                "delta_pct": metric.get("relative_change_pct"),
                "status": "COMPARABLE",
            }
    match = re.fullmatch(
        r"ppa-([0-9]+)-[A-Za-z0-9._-]+-auto-01",
        str(record.get("evaluation_id", "")),
    )
    run_id = int(match.group(1)) if match else None
    return {
        "status": status,
        "classification": selection.status,
        "reason": selection.reason,
        "metrics": measured,
        "run_id": run_id,
        "run_url": (
            f"https://github.com/belsguidetotech/RTLOpt/actions/runs/{run_id}"
            if run_id is not None
            else None
        ),
    }


def _inference_failures(run_dir: Path) -> list[dict]:
    """Expose aborted Designer attempts without inventing evaluation or PPA results."""
    campaign = run_dir / "campaign"
    ledger = campaign / "design-lab.jsonl"
    recorded = {}
    if ledger.is_file():
        for raw in ledger.read_text(encoding="utf-8").splitlines():
            event = json.loads(raw)
            if event.get("event") != "INFERENCE_FAILED":
                continue
            candidate_id = event.get("attempt_id")
            if not isinstance(candidate_id, str) or not re.fullmatch(
                r"[0-9a-f]{12}", candidate_id
            ):
                raise ValueError("Invalid Designer inference failure ledger ID")
            if candidate_id in recorded:
                raise ValueError("Duplicate Designer inference failure ledger ID")
            recorded[candidate_id] = event
    failures = []
    for path in sorted(campaign.glob("*/inference_failure.json")):
        candidate_id = path.parent.name
        if (
            not re.fullmatch(r"[0-9a-f]{12}", candidate_id)
            or path.is_symlink()
            or path.parent.is_symlink()
            or path.resolve().parent != path.parent.resolve()
        ):
            raise ValueError("Unsafe Designer inference failure evidence path")
        receipt = json.loads(path.read_text(encoding="utf-8"))
        if (
            not isinstance(receipt, dict)
            or receipt.get("status") != "INFERENCE_FAILED"
            or receipt.get("candidate_id") != candidate_id
            or not all(
                isinstance(receipt.get(k), str) and receipt[k]
                for k in ("error_code", "stage")
            )
        ):
            raise ValueError("Invalid Designer inference failure evidence")
        event = recorded.pop(candidate_id, None)
        if event is not None and (
            event.get("evidence_sha256") != sha256_file(path)
            or event.get("stage") != receipt["stage"]
            or event.get("error_code") != receipt["error_code"]
        ):
            raise ValueError("Designer inference failure ledger/evidence mismatch")
        failures.append(
            {
                "attempt_id": candidate_id,
                "stage": receipt["stage"],
                "error_code": receipt["error_code"],
                "status": "RECORDED" if event is not None else "UNRECORDED",
                "evidence_path": str(path),
                "evidence_sha256": sha256_file(path),
            }
        )
    if recorded:
        raise ValueError("Missing Designer inference failure evidence referenced by ledger")
    return failures


def export_report(run_dir: Path) -> None:
    run_dir = run_dir.resolve(strict=True)
    identity = json.loads((run_dir / "input.json").read_text())
    admission_path = run_dir / "baseline_admission.json"
    if admission_path.is_file():
        admission = json.loads(admission_path.read_text(encoding="utf-8"))
        if admission.get("status") == "PASS":
            _verified_baseline_admission(run_dir)
    protocol = yaml.safe_load(PROTOCOL.read_text())
    items = [
        (family["id"], check["id"], check["name"])
        for family in protocol["families"]
        for check in family["checks"]
    ]
    if len(items) != 14 or len({c for _, c, _ in items}) != 14:
        raise ValueError("The authoritative 14-check protocol has changed")
    candidates: list[dict] = []
    for proposal in sorted((run_dir / "campaign").glob("*/proposal.json")):
        root = proposal.parent
        p = CandidateProposal.model_validate_json(proposal.read_text(encoding="utf-8"))
        if p.candidate_id != root.name:
            raise ValueError("Candidate proposal ID and directory do not match")
        rtl_file = Path(p.rtl_path)
        if (
            rtl_file.is_symlink()
            or not rtl_file.is_file()
            or not rtl_file.resolve().is_relative_to(root.resolve())
            or sha256_file(rtl_file) != p.candidate_sha256
        ):
            raise ValueError("Candidate RTL missing, outside attempt, or hash mismatch")
        if p.baseline_report_sha256 != sha256_file(run_dir / "baseline/baseline_report.json"):
            raise ValueError("Candidate proposal refers to an untrusted baseline")
        proposal_hash = sha256_file(proposal)
        evaluations = []
        for path in sorted(root.glob("evaluations/*/evaluation.json")):
            evaluation = EvaluationResult.model_validate_json(path.read_text(encoding="utf-8"))
            ref = evaluation.request.candidate.proposal
            if (
                evaluation.candidate_id != p.candidate_id
                or evaluation.design_id != identity["design_id"]
                or evaluation.evaluation_id != path.parent.name
                or ref is None
                or Path(ref.path).resolve() != proposal.resolve()
                or ref.sha256 != proposal_hash
            ):
                raise ValueError("Evaluation identity or proposal evidence mismatch")
            for rtl_ref in evaluation.request.candidate.rtl_files:
                checked = Path(rtl_ref.path)
                if (
                    checked.is_symlink()
                    or not checked.is_file()
                    or sha256_file(checked) != rtl_ref.sha256
                ):
                    raise ValueError("Evaluation candidate RTL hash mismatch")
            raw = evaluation.model_dump(mode="json")
            evaluations.append((str(evaluation.created_at_utc), path, raw))
        evaluations.sort(key=lambda t: (t[0], str(t[1])))
        learning = []
        for path in sorted(root.glob("learning/*/learning.json")):
            lesson = LearningRecord.model_validate_json(path.read_text(encoding="utf-8"))
            evaluation_file = Path(lesson.evaluation.path)
            if (
                lesson.candidate_id != p.candidate_id
                or lesson.evaluation_id != path.parent.name
                or Path(lesson.proposal.path).resolve() != proposal.resolve()
                or lesson.proposal.sha256 != proposal_hash
                or evaluation_file.is_symlink()
                or not evaluation_file.is_file()
                or not evaluation_file.resolve().is_relative_to(root.resolve())
                or sha256_file(evaluation_file) != lesson.evaluation.sha256
            ):
                raise ValueError("Learner record identity or evidence hash mismatch")
            learning.append(
                {
                    "path": str(path),
                    "sha256": sha256_file(path),
                    "next_action": lesson.next_action,
                    "finding": lesson.finding,
                    "feedback_for_designer": lesson.feedback_for_designer,
                    "evaluation_id": lesson.evaluation_id,
                }
            )
        operations = []
        for session_path in sorted(root.glob("physical_automation/*/session.json")):
            if session_path.is_symlink():
                raise ValueError("Physical automation session symlink refused")
            session = json.loads(session_path.read_text(encoding="utf-8"))
            operations.append(
                {
                    "stage": session.get("stage", "UNKNOWN"),
                    "run_id": session.get("run_id"),
                    "published_sha": session.get("published_sha"),
                    "session_path": str(session_path),
                }
            )
        candidates.append(
            {
                "candidate_id": p.candidate_id,
                "candidate_rtl": p.rtl_path,
                "rtl_sha256": p.candidate_sha256,
                "hypothesis": p.hypothesis,
                "proposal_sha256": proposal_hash,
                "evaluation_path": str(evaluations[-1][1]) if evaluations else None,
                "evaluation": evaluations[-1][2] if evaluations else None,
                "learning": learning,
                "physical_operations": operations,
            }
        )
    failures = _inference_failures(run_dir)
    exit_path = run_dir / "agent_exit.json"
    exit_record = json.loads(exit_path.read_text(encoding="utf-8")) if exit_path.is_file() else None
    if exit_record is None:
        execution_status = "NOT_RUN"
    elif exit_record.get("returncode") != 0:
        execution_status = "FAILED"
    elif failures:
        execution_status = "INCOMPLETE"
    else:
        execution_status = "COMPLETE"
    execution = {
        "status": execution_status,
        "returncode": exit_record.get("returncode") if exit_record else None,
        "requested_iterations": exit_record.get("iterations_ceiling") if exit_record else None,
        "evaluated_candidates": sum(c["evaluation"] is not None for c in candidates),
        "inference_failures": failures,
    }
    rows = []
    for candidate in candidates or [None]:
        checks = (
            _checks(candidate["evaluation"], identity["constraints_provided"]) if candidate else {}
        )
        for family, check, name in items:
            state, reason = checks.get(check, ("NOT_RUN", "No generated candidate evaluated"))
            rows.append(
                {
                    "candidate_id": candidate["candidate_id"] if candidate else "NO_CANDIDATE",
                    "family": family,
                    "check_id": check,
                    "name": name,
                    "status": state,
                    "reason": reason,
                    "evaluation_path": candidate["evaluation_path"] if candidate else "",
                }
            )
    out = run_dir / "exports"
    out.mkdir(exist_ok=True)
    with (out / "checks.csv").open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = [
        {
            "candidate_id": c["candidate_id"],
            "candidate_rtl": c["candidate_rtl"],
            "rtl_sha256": c["rtl_sha256"],
            "hypothesis": c["hypothesis"],
            "evaluation_path": c["evaluation_path"],
            "evaluation_status": c["evaluation"].get("overall_status")
            if c["evaluation"]
            else "NOT_RUN",
            "learning": c["learning"],
            "physical_ppa": _physical_summary(c["evaluation"]),
            "physical_operations": c["physical_operations"],
        }
        for c in candidates
    ]
    _write(
        out / "report.json",
        {
            "kind": "EXPLORATORY_DESIGN_LAB_NOT_PREREGISTERED_DAC_TRIAL",
            "design": identity,
            "candidates": summary,
            "execution": execution,
            "checks": rows,
            "baseline_admission": json.loads((run_dir / "baseline_admission.json").read_text())
            if (run_dir / "baseline_admission.json").exists()
            else None,
        },
    )
    lines = [
        f"# RTLRecipe design experiment — {identity['design_id']}",
        "",
        "Exploratory workflow: **not** an independently preregistered DAC A/D trial.",
        "Unavailable/Not Run checks are **not** passes. Estimated power is not measured energy.",
        "",
        f"Baseline: `{run_dir / 'baseline/baseline_report.json'}`",
        "",
        "## Campaign execution",
        "",
        f"Status: **{execution['status']}**",
        f"Evaluated candidates: **{execution['evaluated_candidates']}**"
        + (
            f" / {execution['requested_iterations']} planned attempts"
            if execution["requested_iterations"] is not None
            else ""
        ),
        f"Designer inference failures: **{len(failures)}**",
        "",
        "## New RTL candidates",
        "",
    ]
    if not summary:
        lines.append("No candidate produced. Model inference may be disabled or blocked.")
    for c in summary:
        lines.extend(
            [
                f"### {c['candidate_id']}",
                f"RTL: `{c['candidate_rtl']}`",
                f"Evaluation: **{c['evaluation_status']}**",
                f"Routed PPA: **{c['physical_ppa']['status']}**",
                f"PPA improvement classification: **{c['physical_ppa']['classification']}**",
                f"Hypothesis: {c['hypothesis']}",
                "",
            ]
        )
        if c["physical_ppa"].get("run_url"):
            lines.append(f"GitHub PPA run: {c['physical_ppa']['run_url']}")
        for operation in c["physical_operations"]:
            lines.append(
                f"Physical orchestration: {operation['stage']}; "
                f"run ID: {operation['run_id'] or 'NOT_DISPATCHED'}"
            )
        if c["physical_ppa"]["metrics"]:
            lines.extend(
                [
                    "",
                    "| Physical metric | Baseline | Candidate | Relative change |",
                    "|---|---:|---:|---:|",
                ]
            )
            for name, metric in c["physical_ppa"]["metrics"].items():
                delta = metric["delta_pct"]
                change = f"{delta:+.3f}%" if delta is not None else "NOT_COMPARABLE"
                lines.append(
                    f"| {name} | {metric['baseline']:.6g} {metric['unit']} | "
                    f"{metric['candidate']:.6g} {metric['unit']} | {change} |"
                )
        lines.append("")
        # The 14-check protocol remains independent of the physical-gain label.
        # Do not call a verified-but-unmeasured candidate an improvement.
    lines.extend(
        [
            "## Fourteen verification checks",
            "",
            "| Candidate | Check | Status | Reason |",
            "|---|---|---|---|",
        ]
    )
    for r in rows:
        clean = str(r["reason"]).replace("|", "/").replace("\n", " ")
        lines.append(f"| {r['candidate_id']} | {r['check_id']} | {r['status']} | {clean} |")
    lines.extend(["", "## Designer inference failures", ""])
    if not failures:
        lines.append("None recorded.")
    else:
        lines.extend(
            [
                "| Attempt | Stage | Error code | Ledger evidence |",
                "|---|---|---|---|",
            ]
        )
        for item in failures:
            lines.append(
                f"| {item['attempt_id']} | {item['stage']} | "
                f"{item['error_code']} | {item['status']} |"
            )
        lines.append(
            "Failures do not count as verified RTL candidates or routed PPA results."
        )
    lines.extend(["", "## Learner trajectory", ""])
    for c in summary:
        lines.append(f"### {c['candidate_id']}")
        if not c["learning"]:
            lines.append("No Learner record attached.")
        for item in c["learning"]:
            lines.extend(
                [
                    f"- Next action: **{item['next_action']}**",
                    f"- Finding: {item['finding']}",
                    f"- Feedback: {item['feedback_for_designer']}",
                    f"- Evidence: `{item['path']}`",
                ]
            )
        lines.append("")
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    diagram = [
        "flowchart LR",
        '  Input["Golden RTL / spec / constraints"] --> Baseline["Frozen baseline"]',
    ]
    for i, item in enumerate(summary):
        diagram.extend(
            [
                f'  Baseline --> D{i}["Designer candidate {i + 1}"]',
                f'  D{i} --> E{i}["Evaluator: {item["evaluation_status"]}"]',
                f'  E{i} --> L{i}["Learner evidence / next action"]',
            ]
        )
        if i + 1 < len(summary):
            diagram.append(f"  L{i} --> D{i + 1}")
    if not summary:
        diagram.append('  Baseline --> Pending["No generated candidate"]')
    (out / "trajectory.mmd").write_text("\n".join(diagram) + "\n", encoding="utf-8")
    print(f"Report: {out / 'report.md'}")
    print(f"Candidates: {len(summary)}; 14-check rows: {len(rows)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    prep = actions.add_parser("prepare")
    prep.add_argument("--manifest", required=True, type=Path)
    prep.add_argument("--run-dir", required=True, type=Path)
    run = actions.add_parser("execute")
    run.add_argument("--run-dir", required=True, type=Path)
    run.add_argument("--max-iterations", type=int, default=1)
    run.add_argument("--feedback-mode", choices=["none", "local", "physical"], default="local")
    run.add_argument(
        "--learner-mode", choices=["deterministic", "reflective"], default="deterministic"
    )
    run.add_argument("--physical-branch")
    run.add_argument("--physical-approved", action="store_true")
    run.add_argument("--physical-create-branch", action="store_true")
    report = actions.add_parser("report")
    report.add_argument("--run-dir", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.manifest, args.run_dir)
        return 0
    if args.action == "execute":
        return execute(
            args.run_dir,
            args.max_iterations,
            args.feedback_mode,
            args.learner_mode,
            args.physical_branch,
            args.physical_approved,
            args.physical_create_branch,
        )
    export_report(args.run_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
