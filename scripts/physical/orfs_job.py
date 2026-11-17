"""Validated GitHub Actions environment exports for paired physical jobs."""

from __future__ import annotations

import argparse
import json
import re
import tomllib
from pathlib import Path

from rtlbaseline.backends.physical_profiles import get_profile, validate_sdc
from scripts.physical.verify_candidate import _repo_path, validate_design_contract

PINNED_IMAGE = re.compile(r"openroad/orfs@sha256:[0-9a-f]{64}\Z")
PINNED_COMMIT = re.compile(r"[0-9a-f]{40}\Z")
SAFE_NAME = re.compile(r"[A-Za-z0-9_]+\Z")


def pins_environment(root: Path, manifest: str, pins_file: str) -> dict[str, str]:
    contract = validate_design_contract(root, manifest_path=manifest, pins_file=pins_file)
    path, _ = _repo_path(root.resolve(strict=True), pins_file)
    with path.open("rb") as stream:
        pins = tomllib.load(stream)
    commit = pins["source"]["commit"]
    image = pins["container"]["image"]
    platform = pins["physical"]["platform"]
    if not PINNED_COMMIT.fullmatch(commit) or not PINNED_IMAGE.fullmatch(image):
        raise ValueError("ORFS commit/image must be pinned by immutable SHA")
    if platform != "sky130hd":
        raise ValueError("Generic runner currently supports SKY130HD only")
    profile = get_profile(pins)
    constrained = root.resolve(strict=True) / pins["design"]["constraints"]
    validate_sdc(
        profile,
        constrained,
        pins["physical"]["clock_period_ns"],
        legacy_untyped="profile" not in pins["physical"],
    )
    return {
        "ORFS_COMMIT": commit,
        "ORFS_IMAGE": image,
        "RTLRECIPE_DESIGN_ID": contract["design_id"],
        "RTLRECIPE_PHYSICAL_PROFILE": profile,
    }


def inputs_environment(inputs_path: Path) -> dict[str, str]:
    payload = json.loads(inputs_path.read_text(encoding="utf-8"))
    if payload.get("status") != "PREPARED" or payload.get("platform") != "sky130hd":
        raise ValueError("Cannot run unprepared or unsupported ORFS design")
    nick = payload["design_nicknames"]
    if not all(SAFE_NAME.fullmatch(nick[label]) for label in ("baseline", "candidate")):
        raise ValueError("Unsafe staged ORFS design nickname")
    if nick["baseline"] == nick["candidate"] or payload["flow_variant"] != "base":
        raise ValueError("Non-isolated ORFS designs or unsupported variant")
    return {
        "BASELINE_CONFIG": f"/work/designs/sky130hd/{nick['baseline']}/config.mk",
        "CANDIDATE_CONFIG": f"/work/designs/sky130hd/{nick['candidate']}/config.mk",
    }


def append_env(output: Path, data: dict[str, str]) -> None:
    if output.is_symlink():
        raise ValueError("Environment output cannot be a symlink")
    for key, value in data.items():
        if not re.fullmatch(r"[A-Z_]+", key) or "\n" in value or "\r" in value:
            raise ValueError("Unsafe environment assignment")
    with output.open("a", encoding="utf-8") as stream:
        for key, value in data.items():
            stream.write(f"{key}={value}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pins-env", "inputs-env"))
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--manifest")
    parser.add_argument("--pins")
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--github-env", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "pins-env":
        if not args.manifest or not args.pins:
            parser.error("pins-env needs --manifest and --pins")
        data = pins_environment(args.repo, args.manifest, args.pins)
    else:
        if args.inputs is None:
            parser.error("inputs-env needs --inputs")
        data = inputs_environment(args.inputs)
    append_env(args.github_env, data)
    print(json.dumps({"status": "ENV_VALIDATED", "keys": sorted(data)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
