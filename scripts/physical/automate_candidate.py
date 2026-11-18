"""Resumable, opt-in automation of Designer candidate -> GitHub PPA -> Learner.

Dry-run (default) validates immutable inputs and prints the intended action.
--execute --allow-git-push explicitly authorizes publishing only the candidate
RTL into a dedicated remote test branch, GH Actions dispatch/retrieval, and
local OSS CAD replay. Existing confirmed runs can be reused with --reuse-run-id.
Run under scripts/env/run_with_toolchain.sh to load the pinned OSS CAD Suite.
"""

import argparse
import json
from pathlib import Path

from agents.physical_automation import PhysicalAutomation, PhysicalAutomationConfig


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proposal", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--baseline-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("experiments/counter_12"))
    parser.add_argument("--physical-artifact-dir", type=Path, default=Path("reports/physical_runs"))
    parser.add_argument(
        "--physical-pins", type=Path, default=Path("configs/toolchains/openroad_orfs.toml")
    )
    parser.add_argument(
        "--workflow",
        default="counter12-candidate-ppa.yml",
        choices=("counter12-candidate-ppa.yml", "rtlrecipe-candidate-ppa.yml"),
    )
    parser.add_argument("--github-repo", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument(
        "--create-branch",
        action="store_true",
        help="Create a dedicated physical/ branch after local verification passes",
    )
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--testbench-top", default="counter_12_tb")
    parser.add_argument("--success-marker", default="Your Design Passed")
    parser.add_argument("--liberty", type=Path)
    parser.add_argument("--poll-seconds", type=float, default=20)
    parser.add_argument("--timeout-seconds", type=float, default=7200)
    parser.add_argument(
        "--reuse-run-id", type=int, help="Explicitly reuse this matching successful GitHub run"
    )
    parser.add_argument("--adopt-run-id", type=int, help="Recover a run after interrupted dispatch")
    parser.add_argument("--execute", action="store_true", help="Perform the physical orchestration")
    parser.add_argument(
        "--allow-git-push",
        action="store_true",
        help="Explicitly authorize publishing RTL on the selected test branch",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.reuse_run_id is not None and args.adopt_run_id is not None:
        raise ValueError("Specify only one of --reuse-run-id or --adopt-run-id")
    if args.execute and not args.allow_git_push:
        raise ValueError("Physical execution requires --allow-git-push")
    config = PhysicalAutomationConfig(
        repo_root=args.repo_root,
        proposal=args.proposal,
        manifest=args.manifest,
        baseline_report=args.baseline_report,
        pins=args.physical_pins,
        output_dir=args.output_dir,
        artifact_dir=args.physical_artifact_dir,
        github_repo=args.github_repo,
        branch=args.branch,
        campaign_id=args.campaign_id,
        testbench_top=args.testbench_top,
        success_marker=args.success_marker,
        liberty=args.liberty,
        poll_seconds=args.poll_seconds,
        timeout_seconds=args.timeout_seconds,
        allow_push=args.allow_git_push,
        workflow=args.workflow,
        create_branch=args.create_branch,
    )
    operation = PhysicalAutomation(config)
    if not args.execute:
        print(
            json.dumps(
                {
                    "status": "VALIDATED_ONLY",
                    "candidate_id": operation.candidate_id,
                    "candidate_sha256": operation.candidate_hash,
                    "published_candidate_path": operation.published_path,
                    "github_repo": config.github_repo,
                    "branch": config.branch,
                    "session_path": str(operation.session_path),
                    "next_step": "Pass --execute --allow-git-push to verify, publish, dispatch/reuse, replay and attach",
                },
                indent=2,
            )
        )
        return 0
    output = operation.run(adopt_run_id=args.adopt_run_id, reuse_run_id=args.reuse_run_id)
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
