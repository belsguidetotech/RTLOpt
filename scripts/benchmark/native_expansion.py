"""Register 49 originals, stage reviewed physical scenarios, qualify and collect.

Defaults only print commands; no API calls, inference, or artifact uploads.
"""

import argparse
import json
import re
import shlex
import subprocess
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rtlbaseline.native_expansion import (
    EXPANSION_LOCK,
    ROOT,
    digest,
    file_at,
    read_expansion,
    validate_expansion,
    validate_row,
    verify_asset,
)
from rtlbaseline.native_pilot import validate_pilot

STAGES = {
    "compilation": "compilation",
    "simulation": "functional_validation",
    "synthesis": "generic_synthesis",
}
REPO = "belsguidetotech/RTLOpt"
WORKFLOW = "rtlrecipe-candidate-ppa.yml"


def write_new(path: Path, data: bytes) -> None:
    if path.resolve() != path:
        raise ValueError(f"Unsafe destination: {path}")
    if path.exists():
        if not path.is_file() or path.read_bytes() != data:
            raise ValueError(f"Refusing to overwrite different bytes: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)


def inspect_receipt(row: dict, directory: Path, item: dict) -> tuple[dict, dict]:
    subdir = "rtllm" if row["source"] == "RTLLM" else "secworks"
    qualifier = directory / subdir
    base = qualifier / "staged" / row["id"]
    report_path = qualifier / "results" / row["id"] / "baseline_report.json"
    manifest = base / row["native_manifest"]
    provenance = base / "original_source_provenance.json"
    if (
        item["id"] != row["id"]
        or item["status"] != row["native_status"]
        or any(item.get(k) != v for k, v in row["native_stages"].items())
        or item.get("formal_candidate") is not None
        or item.get("physical_ppa") is not None
        or Path(item["manifest"]) != manifest
        or Path(item["baseline_report"]) != report_path
        or Path(item["provenance"]) != provenance
    ):
        raise ValueError(f"Native receipt differs from inventory: {row['id']}")
    pending = {}
    for name, expected in row["copy_files"].items():
        src = file_at(base, name)
        if digest(src.read_bytes()) != expected:
            raise ValueError(f"Qualified bytes changed: {src}")
        if name in row["originals"]:
            verify_asset(src, row["originals"][name])
        pending[f"{row['base']}/{name}"] = src.read_bytes()
    report_bytes = file_at(qualifier, f"results/{row['id']}/baseline_report.json").read_bytes()
    report = json.loads(report_bytes)
    design = report["design"]
    if (
        design["id"] != row["id"]
        or design["revision"] != row["revision"]
        or design["manifest"]["sha256"] != row["copy_files"][row["native_manifest"]]
        or any(
            report[field]["status"] != row["native_stages"][stage]
            for stage, field in STAGES.items()
        )
    ):
        raise ValueError(f"Native report identity or stages differ: {row['id']}")
    for key, names in (
        ("rtl_files", row["rtl_files"]),
        ("testbenches", row["testbenches"]),
        ("specification", [row["specification"]]),
    ):
        refs = [design[key]] if key == "specification" else design[key]
        if [ref["sha256"] for ref in refs] != [row["copy_files"][name] for name in names]:
            raise ValueError(f"Native report does not bind {key}: {row['id']}")
    if row["native_status"] == "BASELINE_NATIVE_PASS":
        sim = report["functional_validation"]["testbench_result"]
        if (
            sim["testbench"]["sha256"] != row["copy_files"][row["testbenches"][0]]
            or sim["testbench"]["top_module"] != row["testbench_top"]
            or sim["success_marker"] != row["success_marker"]
            or sim["success_marker_found"] is not True
            or sim.get("failure_markers_found") != []
            or sim.get("oracle_dependencies", {}) != row["oracle_dependencies"]
        ):
            raise ValueError(f"Native successful oracle receipt disagrees: {row['id']}")
        if row["expected_native_case_count"] is not None:
            verdict = sim.get("native_summary_validation", {})
            if verdict.get("status") != "PASS" or verdict.get("reported_counts") != [
                row["expected_native_case_count"]
            ]:
                raise ValueError("Secworks native case-count receipt not qualified")
    pending.update({name: value.encode() for name, value in row["generated"].items()})
    if row.get("identity"):
        pending[row["identity"]] = pending[row["rtl"]]
    if {name: digest(data) for name, data in pending.items()} != row["frozen"]:
        raise ValueError("Staged input inventory differs from locked expansion")
    return pending, {
        "id": row["id"],
        "native_report_sha256": digest(report_bytes),
        "native_status": row["native_status"],
        "stages": row["native_stages"],
    }


def stage(priority: Path, remainder: Path, evidence: Path, root: Path = ROOT) -> list[dict]:
    directories = {
        "expansion-priority": priority.resolve(strict=True),
        "expansion-remainder": remainder.resolve(strict=True),
    }
    rows = read_expansion(root)["designs"]
    by_cohort = {}
    for cohort, directory in directories.items():
        summary = json.loads(file_at(directory, "qualification_summary.json").read_bytes())
        by_cohort[cohort] = {item["id"]: item for item in summary}
        expected = {row["id"] for row in rows if row["cohort"] == cohort}
        if set(by_cohort[cohort]) != expected or len(summary) != len(expected):
            raise ValueError(f"Unexpected native summary membership: {cohort}")
    pending = {}
    receipts = []
    for row in rows:
        if row["cohort"] == "original-pilot":
            validate_pilot(
                root / row["manifest"],
                testbench_top=row["testbench_top"],
                success_marker=row["success_marker"],
                pins=root / row["pins"],
                root=root,
            )
            continue
        cohort = row["cohort"]
        files, receipt = inspect_receipt(row, directories[cohort], by_cohort[cohort][row["id"]])
        pending.update(files)
        receipts.append(receipt)
    # All receipts and collisions preflighted before any writes.
    for name, data in pending.items():
        path = root / name
        if (
            path.resolve() != path
            or not path.is_relative_to(root)
            or (path.exists() and (not path.is_file() or path.read_bytes() != data))
        ):
            raise ValueError(f"Unsafe or conflicting destination: {name}")
    for name, data in pending.items():
        write_new(root / name, data)
    result = validate_all(root)
    write_new(evidence.resolve(), (json.dumps(receipts, indent=2) + "\n").encode())
    return result


def validate_all(root: Path = ROOT) -> list[dict]:
    from scripts.physical.verify_candidate import validate_design_contract

    rows = read_expansion(root)["designs"]
    for row in rows:
        if row["admission"] == "EXISTING_PILOT":
            validate_pilot(root / row["manifest"], root=root, pins=root / row["pins"])
        else:
            validate_row(root, row)
            if row.get("manifest"):
                validate_expansion(
                    root / row["manifest"],
                    root=root,
                    testbench_top=row["testbench_top"],
                    success_marker=row["success_marker"],
                    pins=root / row["pins"] if row["pins"] else None,
                )
        if (
            row.get("identity")
            and file_at(root, row["identity"]).read_bytes()
            != file_at(root, row["rtl"]).read_bytes()
        ):
            raise ValueError(f"Identity differs from golden: {row['id']}")
        if row.get("pins"):
            validate_design_contract(root, manifest_path=row["manifest"], pins_file=row["pins"])
    return rows


def select(rows: list[dict], designs: list[str], level: str | None, include_pilot=False):
    selected = [
        r
        for r in rows
        if r["admission"] == "READY_IDENTITY_ATTEMPT"
        or (include_pilot and r["admission"] == "EXISTING_PILOT")
    ]
    if set(designs) - {r["design"] for r in selected}:
        raise ValueError("Unknown, failed or held design selected")
    return [
        r
        for r in selected
        if (not designs or r["design"] in designs) and (not level or r["level"] == level)
    ]


def require_commit(rows: list[dict], branch: str) -> str:
    from scripts.benchmark.native_pilot import git_output

    head = git_output("rev-parse", "HEAD")
    if git_output("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Commit all tracked changes before hosted experiments")
    if git_output("ls-remote", "origin", f"refs/heads/{branch}").split() != [
        head,
        f"refs/heads/{branch}",
    ]:
        raise ValueError("Remote branch differs from local reviewed commit")
    names = {
        EXPANSION_LOCK,
        "datasets/rtlrecipe_v1/RTLLM-LICENSE",
        "rtlbaseline/native_expansion.py",
        "rtlbaseline/native_pilot.py",
        "rtlbaseline/stages/simulation.py",
        "agents/physical_automation.py",
        "scripts/benchmark/native_expansion.py",
    }
    for r in rows:
        names.update(r.get("frozen", {}))
        if r["admission"] == "EXISTING_PILOT":
            from rtlbaseline.native_pilot import LOCK, read_lock

            names.add(LOCK)
            for p in read_lock()["designs"]:
                if p["id"] == r["id"]:
                    names.update(p["frozen"])
                    names.add(p["identity"])
    for name in names:
        committed = subprocess.check_output(["git", "show", f"{head}:{name}"], cwd=ROOT)
        if committed != file_at(ROOT, name).read_bytes():
            raise ValueError(f"Committed bytes differ: {name}")
    return head


def identity_command(row: dict, branch: str, output: Path, run_id=None) -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "scripts.physical.ppa_report",
        "run",
        "--repo",
        REPO,
        "--branch",
        branch,
        "--candidate",
        row["identity"],
        "--manifest",
        row["manifest"],
        "--pins",
        row["pins"],
        "--testbench-top",
        row["testbench_top"],
        "--success-marker",
        row["success_marker"],
        "--output-dir",
        str(output / row["id"]),
    ]
    if run_id is not None:
        cmd.extend(["--run-id", str(run_id)])
    return cmd


def validate_identity_report(row: dict, output: Path, commit: str, root: Path = ROOT) -> dict:
    from scripts.physical.ppa_report import validate

    path = file_at(output.resolve(), f"{row['id']}/ppa_results.json")
    result = json.loads(path.read_bytes())
    p = tomllib.loads(file_at(root, row["pins"]).read_text())
    validate(
        result,
        {
            "repo_commit": commit,
            "design_id": row["id"],
            "candidate_path": row["identity"],
            "golden_rtl_sha256": digest(file_at(root, row["rtl"]).read_bytes()),
            "candidate_rtl_sha256": digest(file_at(root, row["identity"]).read_bytes()),
            "design_manifest_sha256": digest(file_at(root, row["manifest"]).read_bytes()),
            "pins_sha256": digest(file_at(root, row["pins"]).read_bytes()),
            "physical_profile": row["physical_profile"],
            "testbench_top": row["testbench_top"],
            "success_marker": row["success_marker"],
            "orfs_commit": p["source"]["commit"],
            "container_image": p["container"]["image"],
        },
    )
    if not re.fullmatch(r"[0-9]+", str(result.get("run_id"))):
        raise ValueError("Missing identity run ID")
    return result


def read_campaign(row, campaign_dir, commit, root=ROOT):
    """Read the framework's v2 result and linked evidence, not an inferred PPA verdict."""
    from agents.schemas import ExperimentResult, ExperimentSettings

    directory = campaign_dir / row["id"]
    if not directory.exists():
        return None
    candidates = list(directory.glob("*/result.json"))
    if not candidates:
        return {"status": "INCOMPLETE_OR_NOT_STARTED"}
    if len(candidates) != 1:
        raise ValueError("Expected exactly one seed-11 result for this cohort")
    result_path = candidates[0].resolve(strict=True)
    if not result_path.is_relative_to(directory.resolve()):
        raise ValueError("Unsafe campaign result path")
    raw = result_path.read_bytes()
    result = ExperimentResult.model_validate_json(raw)

    def checked(ref):
        path = Path(ref.path)
        if path.is_symlink() or digest(path.read_bytes()) != ref.sha256:
            raise ValueError(f"Campaign evidence digest mismatch: {path}")
        return path.read_bytes()

    exp = ExperimentSettings.model_validate_json(checked(result.experiment))
    ledger = checked(result.ledger)
    for ref in result.evidence:
        checked(ref)
    if (
        result.schema_version != "rtlrecipe.result.v2"
        or result.objective != "ROUTED_PARETO"
        or result.campaign_id != exp.campaign_id
        or exp.runtime_revision != commit
        or exp.design.design_id != row["id"]
        or exp.design.manifest.sha256 != digest(file_at(root, row["manifest"]).read_bytes())
        or exp.testbench_top != row["testbench_top"]
        or exp.success_marker != row["success_marker"]
        or exp.model.get("seed") != 11
        or exp.stop_policy != "fixed_budget"
        or exp.feedback_mode != "auto"
        or not exp.physical
        or exp.physical["contract"]["pins_sha256"]
        != digest(file_at(root, row["pins"]).read_bytes())
    ):
        raise ValueError("Campaign result is not for the reviewed scenario")
    from agents.coordinator import RTLOptCoordinator

    events = [json.loads(line) for line in ledger.decode().splitlines() if line.strip()]
    reflected = {e["candidate_id"] for e in events if e["event"] == "REFLECTED"}
    attempts = []
    for event in events:
        if event["event"] != "COMPLETED":
            continue
        outcome = RTLOptCoordinator.read_outcome(event)
        evaluation = outcome.evaluation
        attempts.append(
            {
                "candidate_id": outcome.proposal.candidate_id,
                "candidate_sha256": outcome.proposal.candidate_sha256,
                "disposition": outcome.disposition,
                "evaluation_status": evaluation.overall_status if evaluation else None,
                "formal_status": evaluation.formal_equivalence.status if evaluation else None,
                "stages": {name: stage.status for name, stage in evaluation.stages.items()}
                if evaluation
                else {},
                "learner_reflected": outcome.proposal.candidate_id in reflected,
                "worker_measured_improvement": outcome.proposal.candidate_id
                in result.measured_improvement_candidate_ids,
            }
        )
    return {
        "attempts": attempts,
        "measured_summary": result.measured_summary,
        "status": result.status,
        "campaign_status": result.campaign_status,
        "attempt_budget": exp.attempt_budget,
        "attempts_started": result.attempts_started,
        "measured_candidate_count": result.measured_candidate_count,
        "measured_improvement_candidate_ids": list(result.measured_improvement_candidate_ids),
        "selected_candidate_ids": list(result.selected_candidate_ids),
        "stop_reason": result.stop_reason,
        "result_sha256": digest(raw),
        "evidence_level": "framework_result_not_independent_replay",
    }


def collect(rows, identity_dir, commit, destination, campaign_dir=None):
    result = []
    for row in rows:
        entry = {
            k: row[k] for k in ("id", "design", "level", "domain", "native_status", "admission")
        }
        entry.update(row["native_stages"])
        entry.update(
            identity_status="NOT_MEASURED",
            identity_run_id=None,
            formal_candidate=None,
            optimization_result=None,
        )
        if row.get("pins") and (identity_dir / row["id"] / "ppa_results.json").is_file():
            try:
                report = validate_identity_report(row, identity_dir, commit)
                entry.update(
                    identity_status="WORKER_IDENTITY_PASS", identity_run_id=report["run_id"]
                )
            except (ValueError, KeyError, OSError) as exc:
                entry.update(identity_status="NOT_QUALIFIED", identity_reason=str(exc))
        if campaign_dir is not None and row.get("pins"):
            try:
                entry["optimization_result"] = read_campaign(row, campaign_dir, commit)
            except (ValueError, KeyError, OSError) as exc:
                entry["optimization_result"] = {"status": "UNVERIFIED", "reason": str(exc)}
        result.append(entry)
    write_new(destination, (json.dumps(result, indent=2) + "\n").encode())
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("stage")
    s.add_argument("--priority-dir", type=Path, required=True)
    s.add_argument("--remainder-dir", type=Path, required=True)
    s.add_argument("--evidence", type=Path, required=True)
    sub.add_parser("validate")
    for action in ("identity", "campaign-commands", "collect"):
        q = sub.add_parser(action)
        q.add_argument("--branch", required=True)
        q.add_argument("--identity-dir", type=Path, required=True)
        q.add_argument("--design", action="append", default=[])
        q.add_argument("--level", choices=["L1", "L2", "L3"])
        q.add_argument("--include-pilot", action="store_true")
        if action == "identity":
            q.add_argument("--execute", action="store_true")
            q.add_argument("--jobs", type=int, default=1)
            q.add_argument("--run-id", type=int)
        if action == "campaign-commands":
            q.add_argument("--stamp", required=True)
            q.add_argument("--iterations", type=int, default=3)
        if action == "collect":
            q.add_argument("--output", type=Path, required=True)
            q.add_argument("--campaign-dir", type=Path)
    args = p.parse_args()
    if args.action == "stage":
        rows = stage(args.priority_dir, args.remainder_dir, args.evidence)
    else:
        rows = validate_all()
    if args.action in ("stage", "validate"):
        print(
            json.dumps(
                [
                    {
                        k: r.get(k)
                        for k in (
                            "id",
                            "design",
                            "level",
                            "native_status",
                            "admission",
                            "pins",
                            "physical_caveat",
                        )
                    }
                    for r in rows
                ],
                indent=2,
            )
        )
        return
    selected = select(rows, args.design, args.level, args.include_pilot)
    if args.action == "identity":
        if args.run_id and len(selected) != 1:
            raise ValueError("Resume run ID requires exactly one design")
        commands = [
            identity_command(r, args.branch, args.identity_dir, args.run_id) for r in selected
        ]
        if args.execute:
            if not 1 <= args.jobs <= 4:
                raise ValueError("Require 1–4 identity workers")
            head = require_commit(selected, args.branch)
            pending = []
            for row, command in zip(selected, commands, strict=True):
                destination = args.identity_dir / row["id"]
                if destination.exists():
                    try:
                        validate_identity_report(row, args.identity_dir, head)
                    except (ValueError, KeyError, OSError):
                        print(
                            f"SKIP existing incomplete/failed receipt: {destination}",
                            file=sys.stderr,
                        )
                    else:
                        print(f"SKIP qualified identity: {row['id']}", file=sys.stderr)
                else:
                    pending.append(command)
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                codes = list(
                    pool.map(
                        lambda command: subprocess.run(command, cwd=ROOT, check=False).returncode,
                        pending,
                    )
                )
            if any(codes):
                raise SystemExit(
                    "Some identity runs failed or require adoption; inspect their run IDs and receipts"
                )
        else:
            print("\n".join(shlex.join(cmd) for cmd in commands))
    elif args.action == "campaign-commands":
        if not args.stamp.isalnum() or not 1 <= args.iterations <= 30:
            raise ValueError("Require alphanumeric stamp and 1–30 iterations")
        head = require_commit(selected, args.branch)
        qualified = []
        for r in selected:
            try:
                validate_identity_report(r, args.identity_dir, head)
            except (ValueError, KeyError, OSError) as exc:
                print(f"SKIP {r['id']}: {exc}", file=sys.stderr)
            else:
                qualified.append(r)
        from scripts.benchmark.native_pilot import campaign_commands

        commands = campaign_commands(qualified, args.stamp, args.iterations)
        for command in commands:
            index = command.index("--output-dir") + 1
            command[index] = command[index].replace(
                "native-pilot-campaign-", "native-expansion-campaign-"
            )
        print("\n".join(shlex.join(c) for c in commands))
        if not qualified:
            raise SystemExit("No worker-qualified identities")
    else:
        head = require_commit(selected, args.branch)
        collect(rows, args.identity_dir, head, args.output.resolve(), args.campaign_dir)


if __name__ == "__main__":
    main()
