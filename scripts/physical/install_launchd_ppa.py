"""Create a macOS LaunchAgent for periodic, one-shot local RTLRecipe PPA checks.

Never starts or stops a service on the user's behalf. Installs only a plist;
explicit `launchctl bootstrap` is required. No GitHub Actions or system root.
"""

from __future__ import annotations

import argparse
import os
import plistlib
import re
import sys
from pathlib import Path

LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]+\Z")


def create_plist(
    *, repo: Path, args_file: Path, python: Path, interval: int, label: str, destination: Path
) -> Path:
    repo = repo.resolve(strict=True)
    args_file = args_file.resolve(strict=True)
    python = python.resolve(strict=True)
    if not LABEL.fullmatch(label) or not 60 <= interval <= 86400:
        raise ValueError("Invalid LaunchAgent label or interval")
    args = args_file.read_text(encoding="utf-8").splitlines()
    if "--execute" not in args or "--watch-seconds" in args:
        raise ValueError("launchd args file must use --execute, not --watch-seconds")
    if "--ssh-host" in args and "--remote-results" not in args:
        raise ValueError("Automatic cluster sync must supply results roots")
    if not (repo / "scripts" / "physical" / "ppa_auto_pipeline.py").is_file():
        raise ValueError("Local PPA worktree is missing the workflow runner")
    log_dir = repo / "experiments" / "ppa-controller"
    log_dir.mkdir(parents=True, exist_ok=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "Label": label,
        "ProgramArguments": [
            str(python),
            "-m",
            "scripts.physical.ppa_auto_pipeline",
            "@" + str(args_file),
        ],
        "WorkingDirectory": str(repo),
        "RunAtLoad": True,
        "StartInterval": interval,
        "StandardOutPath": str(log_dir / "stdout.log"),
        "StandardErrorPath": str(log_dir / "stderr.log"),
    }
    if destination.exists():
        raise FileExistsError("LaunchAgent already exists: inspect it before replacement")
    with destination.open("xb") as f:
        plistlib.dump(data, f, sort_keys=True)
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--args-file", type=Path, required=True)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--interval", type=int, default=300)
    parser.add_argument("--label", default="org.rtlrecipe.local-ppa")
    args = parser.parse_args()
    target = Path.home() / "Library" / "LaunchAgents" / (args.label + ".plist")
    create_plist(
        repo=args.repo,
        args_file=args.args_file,
        python=args.python,
        interval=args.interval,
        label=args.label,
        destination=target,
    )
    print(f"Created {target}")
    print(f"Enable explicitly: launchctl bootstrap gui/{os.getuid()} {target}")
    print(f"Status: launchctl print gui/{os.getuid()}/{args.label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
