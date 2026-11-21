"""Academy-compatible local PPA sidecar: SSH sync -> verified import -> Docker ORFS.

The sidecar requires no GitHub Actions, and never records an Academy promotion.
A future trusted local-provenance replayer is required for Coordinator attachment.
"""

from __future__ import annotations

import argparse
import csv
import fcntl
import json
import re
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any

from scripts.physical import auto_local_ppa as physical
from scripts.physical import ppa_exchange as exchange

HOST = re.compile(r"[A-Za-z0-9_.@-]+\Z")


def _command(args: list[str], *, log_label: str) -> None:
    # No shell evaluation on the Mac. SSH remote commands are individually quoted.
    print(log_label, flush=True)
    subprocess.run(args, check=True, timeout=1800)


def sync_cluster(
    *,
    host: str,
    remote_runner: str,
    remote_repo: str,
    remote_python: str,
    remote_plan: str,
    remote_results: list[str],
    remote_outbox: str,
    local_inbox: Path,
) -> None:
    """Trigger lightweight proof export on cluster, download complete receipts."""
    if not HOST.fullmatch(host):
        raise ValueError("Unsafe SSH host/alias")
    if not remote_results:
        raise ValueError("At least one cluster results root is required")
    for root in remote_results:
        argv = [
            remote_python,
            "-m",
            "scripts.physical.ppa_exchange",
            "export",
            "--source-repo",
            remote_repo,
            "--results-root",
            root,
            "--config",
            remote_plan,
            "--outbox",
            remote_outbox,
        ]
        script = "cd " + shlex.quote(remote_runner) + " && " + " ".join(map(shlex.quote, argv))
        _command(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", host, script],
            log_label=f"EXPORT cluster results {root}",
        )
    local_inbox.mkdir(parents=True, exist_ok=True)
    # Transport only non-executable evidence files; copying does not trust their claims.
    remote = f"{host}:{remote_outbox.rstrip('/')}/"
    _command(
        ["rsync", "-az", "--delay-updates", "--partial", "--", remote, str(local_inbox) + "/"],
        log_label="SYNC verified candidate bundles",
    )


def summary(
    *, plan: dict, items: list[physical.Eligible], output_root: Path, csv_path: Path
) -> list[dict[str, Any]]:
    by_design: dict[str, list[physical.Eligible]] = {}
    for item in items:
        by_design.setdefault(item.design_key, []).append(item)
    rows = []
    for design in plan["designs"]:
        key = design["id"]
        selected = by_design.get(key, [])
        if not selected:
            rows.append(
                {
                    "design": key,
                    "candidate_id": "",
                    "status": "NO_VERIFIED_CANDIDATE",
                    "backend": "",
                    "metrics_json": "",
                }
            )
        for item in selected:
            directory = output_root / key / item.candidate_id
            receipt = directory / "local_ppa.json"
            status = "PENDING"
            backend = ""
            metrics = ""
            if receipt.exists():
                evidence = exchange._json(receipt)
                if (
                    evidence.get("candidate_sha256") != physical.digest(item.candidate)
                    or evidence.get("evaluation_sha256") != item.evaluation_sha256
                ):
                    raise ValueError("Existing physical receipt conflicts with source inputs")
                status = evidence.get("status", "INVALID_RECEIPT")
                backend = evidence.get("execution_backend", "")
                metrics = json.dumps(evidence.get("metrics", {}), sort_keys=True)
            elif directory.exists():
                status = "INCOMPLETE_DO_NOT_OVERWRITE"
            rows.append(
                {
                    "design": key,
                    "candidate_id": item.candidate_id,
                    "status": status,
                    "backend": backend,
                    "metrics_json": metrics,
                }
            )
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    temp = csv_path.with_suffix(csv_path.suffix + ".tmp")
    with temp.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["design", "candidate_id", "status", "backend", "metrics_json"]
        )
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(csv_path)
    return rows


def tick(args: argparse.Namespace) -> list[dict[str, Any]]:
    repo = args.repo.resolve(strict=True)
    physical.REPO = repo
    plan = physical._read_settings(args.config)
    if args.ssh_host:
        sync_cluster(
            host=args.ssh_host,
            remote_runner=args.remote_runner,
            remote_repo=args.remote_repo,
            remote_python=args.remote_python,
            remote_plan=args.remote_plan,
            remote_results=args.remote_results,
            remote_outbox=args.remote_outbox,
            local_inbox=args.inbox,
        )
    stats = exchange.import_exchange(repo=repo, inbox=args.inbox, destination=args.imported_root)
    print("IMPORT", json.dumps(stats, sort_keys=True), flush=True)
    items = exchange.imported_candidates(repo=repo, incoming=args.imported_root, plan=plan)
    print(f"VERIFIED_IMPORTED_CANDIDATES={len(items)}", flush=True)
    if args.execute:
        if args.orfs_checkout is None:
            raise ValueError("--execute requires --orfs-checkout")
        for item in items:
            job = args.output_root / item.design_key / item.candidate_id
            if (job / "local_ppa.json").is_file():
                print(
                    f"SKIP previously completed: {item.design_key}/{item.candidate_id}", flush=True
                )
                continue
            if job.is_dir():
                print(f"BLOCKED incomplete previous run: {job}", flush=True)
                continue
            try:
                physical.evaluate(
                    item,
                    backend=args.backend,
                    orfs_checkout=args.orfs_checkout.resolve(strict=True),
                    output_root=args.output_root.resolve(),
                    timeout=args.timeout_seconds,
                    threads=args.threads,
                )
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                print(
                    f"PHYSICAL_BLOCKED {item.design_key}/{item.candidate_id}: "
                    f"{type(exc).__name__}: {exc}",
                    flush=True,
                )
                # Other candidates remain eligible and are processed independently.
    rows = summary(plan=plan, items=items, output_root=args.output_root, csv_path=args.summary_csv)
    print(
        "STATUS_COUNTS",
        json.dumps(
            {
                status: sum(r["status"] == status for r in rows)
                for status in sorted({r["status"] for r in rows})
            }
        ),
        flush=True,
    )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, fromfile_prefix_chars="@")
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--inbox", type=Path, required=True)
    parser.add_argument("--imported-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--orfs-checkout", type=Path)
    parser.add_argument("--summary-csv", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", help="Allow actual Docker/ORFS execution")
    parser.add_argument("--backend", choices=("docker", "native"), default="docker")
    parser.add_argument("--watch-seconds", type=int, default=0)
    parser.add_argument("--timeout-seconds", type=int, default=7200)
    parser.add_argument("--threads", type=int, default=4)
    # Optional SSH cluster sync: do not guess a hostname or user credentials.
    parser.add_argument(
        "--ssh-host", help="SSH alias or user@host, if automatic cluster transfer desired"
    )
    parser.add_argument("--remote-runner", help="Path to PPA worktree on cluster")
    parser.add_argument("--remote-repo", help="Path to frozen GPU experiment checkout on cluster")
    parser.add_argument("--remote-plan", help="Path to physical design plan on cluster")
    parser.add_argument("--remote-python", help="Path to Python with the PPA module on cluster")
    parser.add_argument("--remote-outbox", help="Export destination on cluster")
    parser.add_argument(
        "--remote-results",
        action="append",
        default=[],
        help="Cluster results root; repeat for several campaigns",
    )
    args = parser.parse_args()
    if args.watch_seconds < 0 or args.timeout_seconds <= 0 or not 1 <= args.threads <= 64:
        parser.error("Invalid polling, timeout or thread settings")
    if args.ssh_host and not all(
        (
            args.remote_runner,
            args.remote_repo,
            args.remote_plan,
            args.remote_python,
            args.remote_outbox,
            args.remote_results,
        )
    ):
        parser.error("Cluster sync requires --remote-* arguments, including a results root")
    repo = args.repo.resolve(strict=True)
    for name in ("imported_root", "output_root", "summary_csv"):
        path = getattr(args, name).resolve()
        if path == repo or not path.is_relative_to(repo):
            parser.error(f"--{name.replace('_', '-')} must be under the local PPA worktree")
    args.output_root.mkdir(parents=True, exist_ok=True)
    with (args.output_root / ".workflow.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Another physical PPA controller already owns this output root")
        while True:
            try:
                tick(args)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                print(f"PIPELINE_BLOCKED {type(exc).__name__}: {exc}", flush=True)
                if not args.watch_seconds:
                    return 1
            if not args.watch_seconds:
                return 0
            time.sleep(args.watch_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
