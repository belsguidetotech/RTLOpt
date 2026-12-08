"""One bounded launch: native design -> local/physical evaluation -> learning -> report."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from agents.full_report import atomic_text, build_report, csv_out, json_out

REPO = Path(__file__).resolve().parents[1]


def command(args, design, root):
    campaign = f"{args.run_id}-{design['id']}"
    # Native runner appends -11 to the campaign. Its remote publication branch
    # is dedicated to this design and experiment, not main.
    cmd = [
        sys.executable,
        "-u",
        "-m",
        "agents.run_campaign",
        "run",
        "--manifest",
        str(REPO / design["manifest"]),
        "--testbench-top",
        design["testbench_top"],
        "--success-marker",
        design["success_marker"],
        "--output-dir",
        str(root),
        "--toolchain-config",
        str(args.toolchain),
        "--campaign-id",
        campaign,
        "--auto-baseline",
        "--feedback-mode",
        "auto",
        "--stop-policy",
        "fixed_budget",
        "--max-iterations",
        str(args.attempts),
        "--seeds",
        "11",
        "--physical-pins",
        str(REPO / design["physical_pins"]),
        "--physical-github-repo",
        args.github_repo,
        "--physical-branch",
        f"physical/full-{campaign}",
        "--physical-create-branch",
        "--physical-allow-git-push",
        "--allow-remote-model",
        "--execute",
    ]
    if args.learner == "reflective":
        cmd.append("--full-reflective")
    return cmd, campaign + "-11"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--catalog",
        type=Path,
        default=REPO / "configs/experiments/open_source_smoke_local_ppa.json",
    )
    p.add_argument(
        "--design",
        action="append",
        required=True,
        help="Catalog ID, repeat for multiple designs; or all",
    )
    p.add_argument("--run-id", required=True)
    p.add_argument("--attempts", type=int, default=2)
    p.add_argument("--learner", choices=["reflective", "deterministic"], default="reflective")
    p.add_argument("--toolchain", type=Path, default=REPO / "configs/toolchains/oss_cad_suite.toml")
    p.add_argument("--github-repo", default="belsguidetotech/RTLOpt")
    p.add_argument("--resume", action="store_true")
    p.add_argument(
        "--execute",
        action="store_true",
        help="Authorize API calls and candidate publication to dedicated GitHub branches",
    )
    a = p.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,35}", a.run_id) or not 1 <= a.attempts <= 100:
        p.error("Use a safe run ID and 1..100 attempts")
    a.toolchain = a.toolchain.resolve(strict=True)
    catalog = json.loads(a.catalog.read_text())
    designs = catalog["designs"]
    if len({d["id"] for d in designs}) != len(designs):
        p.error("Duplicate design IDs")
    chosen = designs if a.design == ["all"] else [d for d in designs if d["id"] in a.design]
    if not chosen or (a.design != ["all"] and set(a.design) != {d["id"] for d in chosen}):
        p.error("Unknown design ID; available: " + ", ".join(d["id"] for d in designs))
    root = REPO / "experiments" / "academy-full" / a.run_id
    plan = []
    for d in chosen:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,45}", d["id"]):
            p.error("Unsafe design ID")
        for name in ("manifest", "physical_pins"):
            path = (REPO / d[name]).resolve(strict=True)
            if not path.is_relative_to(REPO):
                p.error("Frozen design inputs must be repository-contained")
        cmd, campaign = command(a, d, root / d["id"])
        plan.append({"design": d["id"], "campaign": campaign, "command": cmd})
    print(
        json.dumps({"mode": "EXECUTE" if a.execute else "DRY_RUN", "plan": plan}, indent=2),
        flush=True,
    )
    if not a.execute:
        return 0
    if (
        not shutil.which("gh")
        or subprocess.run(
            ["gh", "auth", "status"], cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode
    ):
        p.error("Authenticate the GitHub CLI first")
    if not os.environ.get("RTLOPT_LLM_API_KEY") or (
        a.learner == "reflective" and not os.environ.get("RTLOPT_LEARNER_API_KEY")
    ):
        p.error("Missing Designer or Learner API key")
    # Require all changes to reviewed runtime/config inputs to be committed.
    # Untracked experiment output is allowed and is never added/pushed here.
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO, text=True
    ).strip():
        p.error("Commit reviewed runtime/config changes before executing")
    if root.exists() and not a.resume:
        p.error("Run directory already exists; use a different ID or explicit --resume")
    root.mkdir(parents=True, exist_ok=True)
    identity = {
        "plan": plan,
        "learner": a.learner,
        "attempts": a.attempts,
        "revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO, text=True
        ).strip(),
    }
    with (root / ".workflow.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        frozen = root / "plan.json"
        if frozen.exists() and json.loads(frozen.read_text()) != identity:
            p.error("Run plan changed; use a fresh run ID")
        if not frozen.exists():
            json_out(frozen, identity)
        summaries = []
        for job in plan:
            out = root / job["design"]
            log_path = root / f"{job['design']}.console.log"
            rc = 1
            try:
                print(f"===== FULL WORKFLOW {job['design']} =====", flush=True)
                with log_path.open("a", encoding="utf-8") as log:
                    with subprocess.Popen(
                        job["command"],
                        cwd=REPO,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        bufsize=1,
                    ) as proc:
                        for line in proc.stdout:
                            print(line, end="", flush=True)
                            log.write(line)
                            log.flush()
                        rc = proc.wait()
            except KeyboardInterrupt:
                # Popen shares terminal process group. No new design is launched
                # after interrupt; native intents preserve ambiguous dispatches.
                rc = 130
            except Exception as exc:
                print(f"Workflow invocation failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            try:
                summary = build_report(
                    out / job["campaign"],
                    out / "reports",
                    campaign=job["campaign"],
                    budget=a.attempts,
                    reflective=a.learner == "reflective",
                    returncode=rc,
                )
            except Exception as exc:
                summary = {
                    "campaign": job["campaign"],
                    "status": "REPORT_ERROR",
                    "process_exit_code": rc,
                    "error": str(exc),
                }
                json_out(out / "reports" / "summary.json", summary)
            summaries.append({"design": job["design"], **summary})
            json_out(root / "benchmark_summary.json", summaries)
            csv_out(
                root / "benchmark_summary.csv",
                summaries,
                [
                    "design",
                    "status",
                    "budget",
                    "reserved",
                    "physical_evaluations",
                    "accepted_reflections",
                    "physical_feedback_transitions",
                    "selected_candidate_ids",
                    "process_exit_code",
                ],
            )
            lines = [
                "# Academy full workflow benchmark",
                "",
                "| Design | Status | Physical evaluations | Closed-loop physical feedback transitions |",
                "|---|---|---:|---:|",
            ]
            lines += [
                f"| {r['design']} | {r['status']} | {r.get('physical_evaluations', '—')} | {r.get('physical_feedback_transitions', '—')} |"
                for r in summaries
            ]
            atomic_text(root / "benchmark_report.md", "\n".join(lines) + "\n")
            print(json.dumps(summary, sort_keys=True), flush=True)
            if rc == 130:
                return 130
        return int(
            any(s["status"] not in {"COMPLETE", "COMPLETE_NO_PHYSICAL_ELIGIBLE"} for s in summaries)
        )


if __name__ == "__main__":
    raise SystemExit(main())
