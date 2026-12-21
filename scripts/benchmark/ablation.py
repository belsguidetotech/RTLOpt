"""Execute and collect a preregistered RTLRecipe three-arm study in isolation.

No inference or hosted jobs without --execute; historical runs remain untouched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from agents.ablation_control import (
    ARMS,
    PLAN,
    SAMPLING_AMENDMENT,
    SAMPLING_MODES,
    SOURCE_LOCK,
    job_name,
    scheduled_jobs,
    trial_path,
    validate_seed_flags,
    write_new,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "rtlrecipe.ablation.study.v2"
QUALIFICATION_AMENDMENT = Path("datasets/rtlrecipe_v1/ablation-qualification-amendment-v1.json")
PINS = "configs/toolchains/oss_cad_suite.toml"
REPO = "belsguidetotech/RTLOpt"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean_revision():
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, text=True
    ).strip():
        raise ValueError("Use a clean committed checkout for all research arms")
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


def normalized_model(model):
    data = json.loads(json.dumps(model))
    data.pop("seed", None)
    data.pop("research_ablation", None)
    data["reflective_learner"].pop("seed", None)
    return data


def configured_model(sampling_mode="seeded"):
    from agents.reflective_learner import ReflectiveConfig
    from agents.run_designer import load_designer_kwargs, load_learner_kwargs

    kwargs = load_designer_kwargs()
    learner = load_learner_kwargs(kwargs)
    if kwargs.get("provider") != "openai_compatible":
        raise ValueError("Use the configured hosted Designer")
    validate_seed_flags(sampling_mode, kwargs.get("send_seed"), learner["send_seed"])
    if os.environ.get("RTLOPT_LEARNER_SEED"):
        raise ValueError("Unset RTLOPT_LEARNER_SEED; the schedule owns replicate labels")
    for key in (kwargs["api_key_env"], learner["key_env"]):
        if not os.environ.get(key):
            raise ValueError("Both configured API credentials must be available")
    model = {k: asdict(v) if k == "inference_policy" else v for k, v in kwargs.items()}
    model["reflective_learner"] = asdict(ReflectiveConfig(**learner, seed=11))
    return normalized_model(model)


def load_plan():
    plan = json.loads((ROOT / PLAN).read_text())
    lock = json.loads((ROOT / SOURCE_LOCK).read_text())
    rows = {row["id"]: row for row in lock["designs"]}
    for selected in plan["selected_designs"]:
        row = rows[selected["design_id"]]
        if any(row[k] != selected[k] for k in ("manifest", "pins", "level", "domain")):
            raise ValueError("Selected design differs from original source lock")
    scheduled_jobs(plan)
    return plan, rows


def study_root(name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,30}", name):
        raise ValueError("Safe short study name required")
    path = ROOT / "experiments" / f"ablation-{name}"
    if path.resolve() != path or path.parent.resolve() != path.parent:
        raise ValueError("Study directory symlink refused")
    return path


def identity_receipt(directory, row, revision):
    """Validate a deterministic, separate worker run, not an optimization result."""
    from scripts.benchmark.native_expansion import validate_identity_report

    if (ROOT / row["identity"]).read_bytes() != (ROOT / row["rtl"]).read_bytes():
        raise ValueError("Qualification candidate is not the original RTL")
    result = validate_identity_report(row, directory, revision, root=ROOT)
    if result["candidate_rtl_sha256"] != result["golden_rtl_sha256"]:
        raise ValueError("Worker did not measure an identity candidate")
    path = directory / row["id"] / "ppa_results.json"
    return {
        "status": "WORKER_IDENTITY_PASS",
        "design_id": row["id"],
        "run_id": str(result["run_id"]),
        "path": str(path),
        "sha256": sha(path),
    }


def qualification_checks(study, rows):
    """Qualify infrastructure/controls, never require an optimization success."""
    return {
        "is_pilot": study["pilot"],
        "independent_identity_worker_pass": bool(
            study.get("identity_qualification")
            and study["identity_qualification"]["status"] == "WORKER_IDENTITY_PASS"
        ),
        "all_three_arms_complete": len(rows) == 3
        and {r["arm"] for r in rows} == set(ARMS)
        and all(
            r["status"] == "COMPLETE" and r["attempts_started"] == r["attempt_budget"] == 3
            for r in rows
        ),
        "all_dispatch_receipts_pass": all(r.get("dispatch_confirmed") is True for r in rows),
        "all_physical_admissions_accounted_for": all(
            (counts := r.get("physical_admission_counts")) is not None
            and set(counts) == {"NOT_ADMITTED", "MEASURED", "UNAVAILABLE"}
            and all(type(n) is int and n >= 0 for n in counts.values())
            and sum(counts.values()) == r["attempt_budget"]
            and counts["MEASURED"] == r["physical_measured"]
            and counts["UNAVAILABLE"] == 0
            for r in rows
        ),
    }


def read_study(path):
    path = path.resolve(strict=True)
    study = json.loads(path.read_text())
    mode = study["sampling_mode"]
    validate_seed_flags(
        mode, study["model"]["send_seed"], study["model"]["reflective_learner"]["send_seed"]
    )
    amendment = sha(ROOT / SAMPLING_AMENDMENT) if mode == "unseeded" else None
    plan, rows = load_plan()
    if (
        path != study_root(study["name"]) / "study.json"
        or study["schema_version"] != SCHEMA
        or type(study["pilot"]) is not bool
        or study["plan_sha256"] != sha(ROOT / PLAN)
        or study["sampling_amendment_sha256"] != amendment
        or study["qualification_amendment_sha256"] != sha(ROOT / QUALIFICATION_AMENDMENT)
        or study["source_lock_sha256"] != sha(ROOT / SOURCE_LOCK)
        or study["jobs"] != scheduled_jobs(plan, pilot=study["pilot"])
        or set(study["references"]) != {j["design_id"] for j in study["jobs"]}
        or study["runtime_revision"] != clean_revision()
    ):
        raise ValueError("Study no longer matches its frozen plan or runtime")
    if study["pilot"]:
        row = rows[study["jobs"][0]["design_id"]]
        expected_identity = identity_receipt(
            path.parent / "identity", row, study["runtime_revision"]
        )
        if study["identity_qualification"] != expected_identity:
            raise ValueError("Frozen identity qualification changed")
    elif study["identity_qualification"] is not None:
        raise ValueError("Identity qualification belongs only to the separate pilot")
    for design, ref in study["references"].items():
        expected = path.parent / "references" / design / "baseline_report.json"
        if (
            ref["path"] != str(expected)
            or expected.resolve(strict=True) != expected
            or sha(expected) != ref["sha256"]
        ):
            raise ValueError("Frozen shared baseline changed")
    return study, rows


def branch_name(study, job):
    return f"physical/ab-{study['name']}-{job['design_id']}-{job['seed']}-{job['arm']}"


def marker(study_path, arm):
    return {
        "arm": arm,
        "study_sha256": sha(study_path),
        "study_name": study_path.parent.name,
        "sampling_mode": json.loads(study_path.read_text())["sampling_mode"],
    }


def admit_args(args):
    """Refuse ad hoc controls and changes to the preregistered job inputs."""
    if not args.research_study or not args.research_ablation_arm or not args.execute:
        raise ValueError("Research execution needs a frozen study, arm and --execute")
    path = args.research_study.resolve(strict=True)
    study, rows = read_study(path)
    candidates = [
        job
        for job in study["jobs"]
        if args.research_ablation_arm == job["arm"]
        and args.seeds == [job["seed"]]
        and args.campaign_id == job_name(job)
        and args.manifest.resolve() == ROOT / rows[job["design_id"]]["manifest"]
    ]
    if len(candidates) != 1:
        raise ValueError("Requested campaign not in frozen schedule")
    job = candidates[0]
    row = rows[job["design_id"]]
    if (
        args.output_dir.resolve() != path.parent / job_name(job)
        or args.max_iterations != 3
        or args.stop_policy != "fixed_budget"
        or args.feedback_mode != "auto"
        or args.optimization_parent != "pareto"
        or args.experience_chars != 65536
        or args.experience_from
        or args.auto_baseline
        or args.baseline_report is None
        or args.baseline_report.resolve() != Path(study["references"][job["design_id"]]["path"])
        or args.liberty is not None
        or args.toolchain_config is None
        or args.toolchain_config.resolve() != ROOT / PINS
        or args.physical_pins is None
        or args.physical_pins.resolve() != ROOT / row["pins"]
        or args.testbench_top != row["testbench_top"]
        or args.success_marker != row["success_marker"]
        or args.physical_github_repo != REPO
        or args.physical_branch != branch_name(study, job)
        or not args.physical_create_branch
        or not args.physical_allow_git_push
        or not args.allow_remote_model
        or args.physical_adopt_run_id is not None
    ):
        raise ValueError("Ablation inputs, output, budget or physical authorization differ")
    return marker(path, job["arm"])


def validate_settings(settings, path):
    """Both live runner and offline collector check identical frozen settings."""
    path = Path(path).resolve(strict=True)
    study, rows = read_study(path)
    research = settings.model.get("research_ablation") or {}
    job = {
        "design_id": settings.design.design_id,
        "seed": settings.model["seed"],
        "arm": research.get("arm"),
        "attempt_budget": settings.attempt_budget,
    }
    if job not in study["jobs"]:
        raise ValueError("Experiment not in study schedule")
    row = rows[job["design_id"]]
    contract = settings.physical or {}
    from agents.schemas import EvaluationPolicy

    fixed_policy = EvaluationPolicy(
        enabled_stages=EvaluationPolicy().enabled_stages,
        required_gates=EvaluationPolicy().required_gates + ("generic_synthesis",),
        synthesize_after_unproved=True,
    )
    if (
        research != marker(path, job["arm"])
        or settings.campaign_id != trial_path(path.parent, job).name
        or settings.runtime_revision != study["runtime_revision"]
        or normalized_model(settings.model) != study["model"]
        or settings.model["reflective_learner"]["seed"] != job["seed"]
        or settings.source_files != study["source_files"]
        or settings.toolchain != study["toolchain"]
        or settings.policy != fixed_policy
        or settings.design.baseline_report.model_dump(mode="json")
        != study["references"][job["design_id"]]
        or settings.design.manifest.path != str(ROOT / row["manifest"])
        or settings.testbench_top != row["testbench_top"]
        or settings.success_marker != row["success_marker"]
        or settings.behavioral_contract is None
        or settings.liberty is not None
        or settings.experience_sources
        or settings.experience_chars != 65536
        or settings.optimization_parent != "pareto"
        or settings.feedback_mode != "auto"
        or settings.stop_policy != "fixed_budget"
        or contract.get("branch") != branch_name(study, job)
        or contract.get("repository") != REPO
        or contract.get("create_branch") is not True
        or contract.get("contract", {}).get("pins") != row["pins"]
    ):
        raise ValueError("Experiment drift relative to frozen study")
    return job


def command(study_path, study, job, row):
    return [
        sys.executable,
        "-m",
        "agents.run_campaign",
        "run",
        "--manifest",
        row["manifest"],
        "--output-dir",
        str(study_path.parent / job_name(job)),
        "--testbench-top",
        row["testbench_top"],
        "--success-marker",
        row["success_marker"],
        "--toolchain-config",
        PINS,
        "--baseline-report",
        study["references"][job["design_id"]]["path"],
        "--campaign-id",
        job_name(job),
        "--seeds",
        str(job["seed"]),
        "--max-iterations",
        "3",
        "--stop-policy",
        "fixed_budget",
        "--feedback-mode",
        "auto",
        "--execute",
        "--allow-remote-model",
        "--physical-pins",
        row["pins"],
        "--physical-github-repo",
        REPO,
        "--physical-branch",
        branch_name(study, job),
        "--physical-create-branch",
        "--physical-allow-git-push",
        "--research-study",
        str(study_path),
        "--research-ablation-arm",
        job["arm"],
    ]


def create_study(name, pilot, pilot_path, sampling_mode="seeded", *, identity_branch=None):
    from agents.run_campaign import _source_identity
    from agents.toolchain_preflight import run_preflight
    from rtlbaseline.native_pilot import validate_pilot

    revision = clean_revision()
    plan, rows = load_plan()
    model = configured_model(sampling_mode)
    toolchain = run_preflight(ROOT / PINS)
    source_files = _source_identity()
    root = study_root(name)
    jobs = scheduled_jobs(plan, pilot=pilot)
    if pilot != bool(identity_branch):
        raise ValueError("A pilot requires an explicit reviewed --identity-branch")
    if not pilot:
        if not pilot_path:
            raise ValueError("Full study requires a successful qualification study")
        qualification, _ = read_study(pilot_path)
        report = collect(pilot_path)
        if (
            not qualification["pilot"]
            or qualification["sampling_mode"] != sampling_mode
            or qualification["model"] != model
            or qualification["toolchain"] != toolchain
            or qualification["source_files"] != source_files
            or report["qualifies"] is not True
        ):
            raise ValueError("Qualification failed or settings differ; do not dispatch full study")
    root.mkdir(parents=True, exist_ok=False)
    identity = None
    if pilot:
        # A separate deterministic identity run verifies the same pinned worker
        # independently of model output. It is never a scored attempt.
        from scripts.benchmark.native_expansion import identity_command, require_commit

        row = rows[jobs[0]["design_id"]]
        if require_commit([row], identity_branch) != revision:
            raise ValueError("Identity worker branch differs from study runtime")
        subprocess.run(
            identity_command(row, identity_branch, root / "identity"),
            cwd=ROOT,
            check=True,
        )
        identity = identity_receipt(root / "identity", row, revision)
    refs = {}
    for design in dict.fromkeys(j["design_id"] for j in jobs):
        row = rows[design]
        if not validate_pilot(
            ROOT / row["manifest"],
            root=ROOT,
            testbench_top=row["testbench_top"],
            success_marker=row["success_marker"],
            pins=ROOT / row["pins"],
        ):
            raise ValueError("Original source contract missing")
        destination = root / "references" / design
        subprocess.run(
            [
                sys.executable,
                "-m",
                "agents.run_campaign",
                "prepare",
                "--manifest",
                row["manifest"],
                "--output-dir",
                str(destination),
                "--testbench-top",
                row["testbench_top"],
                "--success-marker",
                row["success_marker"],
                "--toolchain-config",
                PINS,
            ],
            cwd=ROOT,
            check=True,
        )
        report = destination / "baseline_report.json"
        refs[design] = {"path": str(report), "sha256": sha(report)}
    study = {
        "schema_version": SCHEMA,
        "name": name,
        "pilot": pilot,
        "sampling_mode": sampling_mode,
        "sampling_amendment_sha256": (
            sha(ROOT / SAMPLING_AMENDMENT) if sampling_mode == "unseeded" else None
        ),
        "qualification_amendment_sha256": sha(ROOT / QUALIFICATION_AMENDMENT),
        "identity_qualification": identity,
        "runtime_revision": revision,
        "source_files": source_files,
        "source_lock_sha256": sha(ROOT / SOURCE_LOCK),
        "plan_sha256": sha(ROOT / PLAN),
        "model": model,
        "toolchain": toolchain,
        "jobs": jobs,
        "references": refs,
        "qualification_study_sha256": sha(pilot_path) if pilot_path else None,
    }
    study_path = root / "study.json"
    write_new(study_path, study)
    return study_path


def run_study(path):
    study, rows = read_study(path)
    # No implicit resume: even failed jobs have a unique run receipt and planned denominator.
    if any(trial_path(path.parent, job).exists() for job in study["jobs"]):
        raise ValueError("Study already attempted; use collect, never silently repeat trials")
    for job in study["jobs"]:
        print(f"ABLATION {job['design_id']} seed={job['seed']} arm={job['arm']}", flush=True)
        cmd = command(path, study, job, rows[job["design_id"]])
        process = subprocess.run(cmd, cwd=ROOT, check=False)
        receipt = path.parent / "dispatch" / f"{trial_path(path.parent, job).name}.json"
        write_new(receipt, {"job": job, "returncode": process.returncode})
        if study["pilot"] and process.returncode:
            break
    return collect(path)


def collect(path):
    from scripts.benchmark.grade import audit

    path = path.resolve(strict=True)
    study, _ = read_study(path)
    rows = []
    grades = []
    for job in study["jobs"]:
        result = trial_path(path.parent, job) / "ablation_result.json"
        receipt_path = path.parent / "dispatch" / f"{result.parent.name}.json"
        item = {
            **job,
            "status": "NOT_RUN",
            "verdict": "NOT_MEASURED",
            "attempts_started": 0,
            "formal_proved": 0,
            "physical_measured": 0,
        }
        if result.is_file():
            try:
                grade = audit(result, ROOT, ablation_study=path)
                dispatch_confirmed = (
                    receipt_path.is_file()
                    and json.loads(receipt_path.read_text()) == {"job": job, "returncode": 0}
                )
                grades.append(grade)
                item.update(
                    dispatch_confirmed=dispatch_confirmed,
                    physical_admission_counts=grade["physical_admission_counts"],
                    status=grade["campaign_status"],
                    verdict=grade["status"],
                    attempts_started=grade["attempts_started"],
                    formal_proved=grade["task_counts"]["T06"].get("PROVED", 0),
                    physical_measured=grade["measured_candidates"],
                    result_sha256=grade["result_sha256"],
                    resource_totals=grade["resource_totals"],
                    inference_routes=grade["inference_routes"],
                    formal_recovery_transitions=sum(
                        previous["tasks"]["T06"]["status"] in {"ERROR", "INCONCLUSIVE", "FAIL"}
                        and current["tasks"]["T06"]["status"] == "PROVED"
                        for previous, current in zip(grade["attempts"], grade["attempts"][1:])
                    ),
                    functional_recovery_transitions=sum(
                        previous["tasks"]["T04"]["status"] == "FAIL"
                        and current["tasks"]["T04"]["status"] == "PASS"
                        for previous, current in zip(grade["attempts"], grade["attempts"][1:])
                    ),
                    runtime_seconds=(
                        grade["attempts"][0]["tasks"]["T13"].get("runtime_seconds")
                        if grade["attempts"]
                        else None
                    ),
                )
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                item.update(status="REJECTED", reason=str(exc))
        elif receipt_path.exists() or result.parent.exists():
            item.update(status="INCOMPLETE", reason="No finalized audited result")
        rows.append(item)
    groups = {}
    for arm in ARMS:
        selected = [r for r in rows if r["arm"] == arm]
        counts = Counter(r["status"] for r in selected)
        improved = sum(
            r["status"] == "COMPLETE" and r["verdict"] == "IMPROVEMENT" for r in selected
        )
        observed = [r for r in selected if "resource_totals" in r]
        resources = {}
        for agent in ("designer", "learner"):
            totals = [r["resource_totals"][agent] for r in observed]
            resources[agent] = {"audited_jobs": len(totals)}
            for metric in (
                "recorded_inference_calls",
                "recorded_total_tokens",
                "recorded_cost_usd",
                "recorded_latency_seconds",
            ):
                # A/B's zero recorded Learner calls are real; missing cost/tokens
                # are not zero unless the audited call count is explicitly zero.
                values = [0 if t["recorded_inference_calls"] == 0 else t[metric] for t in totals]
                resources[agent][metric] = (
                    sum(values) if values and all(v is not None for v in values) else None
                )
        groups[arm] = {
            "scheduled": len(selected),
            "statuses": dict(counts),
            "complete_verdicts": dict(
                Counter(r["verdict"] for r in selected if r["status"] == "COMPLETE")
            ),
            "completed_improved": improved,
            "improvement_rate_all": improved / len(selected),
            "formal_proved": sum(r["formal_proved"] for r in selected),
            "physical_measured": sum(r["physical_measured"] for r in selected),
            "observed_improved_including_incomplete": sum(
                r["verdict"] == "IMPROVEMENT" for r in selected
            ),
            "resources_from_audited_jobs": resources,
            "functional_recovery_transitions": sum(
                r.get("functional_recovery_transitions", 0) for r in observed
            ),
            "formal_recovery_transitions": sum(
                r.get("formal_recovery_transitions", 0) for r in observed
            ),
        }
    by_pair = {}
    for row in rows:
        key = f"{row['design_id']}:{row['seed']}"
        by_pair.setdefault(key, {})[row["arm"]] = row
    paired = []
    for key, arms in by_pair.items():
        paired.append(
            {
                "pair": key,
                "all_complete": all(arms[a]["status"] == "COMPLETE" for a in ARMS),
                "verdicts": {a: arms[a]["verdict"] for a in ARMS},
                "formal_proved": {a: arms[a]["formal_proved"] for a in ARMS},
                "physical_measured": {a: arms[a]["physical_measured"] for a in ARMS},
                "complete_improvement_delta_B_minus_A": (
                    int(arms["B"]["verdict"] == "IMPROVEMENT")
                    - int(arms["A"]["verdict"] == "IMPROVEMENT")
                    if all(arms[a]["status"] == "COMPLETE" for a in ("A", "B"))
                    else None
                ),
                "complete_improvement_delta_C_minus_B": (
                    int(arms["C"]["verdict"] == "IMPROVEMENT")
                    - int(arms["B"]["verdict"] == "IMPROVEMENT")
                    if all(arms[a]["status"] == "COMPLETE" for a in ("B", "C"))
                    else None
                ),
            }
        )
    checks = qualification_checks(study, rows)
    return {
        "schema_version": "rtlrecipe.ablation.study-report.v2",
        "qualification_checks": checks,
        "identity_qualification": study.get("identity_qualification"),
        "study_sha256": sha(path),
        "pilot": study["pilot"],
        "sampling_mode": study["sampling_mode"],
        "seed_label_semantics": (
            "Local repetition labels only; no seed sent to provider"
            if study["sampling_mode"] == "unseeded"
            else "Provider-directed seed requests; determinism not established"
        ),
        "qualifies": all(checks.values()),
        "scheduled": len(rows),
        "groups": groups,
        "pairs": paired,
        "jobs": rows,
        "grades": grades,
        "limitations": [
            "Worker-validated PPA only, not independent replay.",
            "Missing/rejected/incomplete jobs retained in scheduled denominator.",
            "Previously evaluated six-design exploratory sample, not held out.",
            (
                "Unseeded repetitions matched by design and repetition label; "
                "not matched provider RNG streams or proven independent samples."
                if study["sampling_mode"] == "unseeded"
                else "Paired requested seeds, not proven independent samples."
            ),
            "Equal attempt budgets do not establish equal token budgets.",
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--pilot", action="store_true")
    run = sub.add_parser("run")
    run.add_argument("--name", required=True)
    run.add_argument("--pilot", action="store_true")
    run.add_argument("--qualification", type=Path)
    run.add_argument(
        "--identity-branch",
        help="Pilot only: remote reviewed branch matching the local runtime revision",
    )
    run.add_argument("--sampling-mode", choices=SAMPLING_MODES, default="seeded")
    run.add_argument("--execute", action="store_true", required=True)
    report = sub.add_parser("collect")
    report.add_argument("--study", type=Path, required=True)
    report.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.action == "plan":
        plan, _ = load_plan()
        print(json.dumps(scheduled_jobs(plan, pilot=args.pilot), indent=2))
    elif args.action == "run":
        if args.pilot and args.qualification:
            p.error("A pilot does not use a prior qualification")
        path = create_study(
            args.name,
            args.pilot,
            args.qualification,
            args.sampling_mode,
            identity_branch=args.identity_branch,
        )
        report = run_study(path)
        write_new(path.parent / "initial_report.json", report)
        print(json.dumps({k: v for k, v in report.items() if k != "grades"}, indent=2))
        return int(not report["qualifies"]) if args.pilot else 0
    else:
        result = collect(args.study)
        write_new(args.output, result)
        print(json.dumps({k: v for k, v in result.items() if k != "grades"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
