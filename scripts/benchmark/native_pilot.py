"""Stage qualified originals, validate frozen inputs, dispatch identity characterization."""

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

from rtlbaseline.native_pilot import (
    ROOT,
    ordinary_file,
    read_lock,
    sha256,
    validate_pilot,
    verify_original,
)

REPOSITORY = "belsguidetotech/RTLOpt"
WORKFLOW = "rtlrecipe-candidate-ppa.yml"


def stage(qualification: Path, root: Path = ROOT) -> list[dict]:
    """Copy previously qualified contents; never rewrite an original or make a new oracle."""
    qualification = qualification.resolve(strict=True)
    lock = read_lock(root)
    summary = json.loads(ordinary_file(qualification, "qualification_summary.json").read_bytes())
    pending = {}
    for row in lock["designs"]:
        matches = [item for item in summary if item["id"] == row["staged_id"]]
        if len(matches) != 1:
            raise ValueError(f"Missing unique native qualification: {row['design']}")
        result = matches[0]
        if result["status"] != "BASELINE_NATIVE_PASS" or any(
            result.get(key) != "PASS" for key in ("compilation", "simulation", "synthesis")
        ):
            raise ValueError(f"Native baseline did not pass: {row['design']}")
        base = qualification / "staged" / row["staged_id"]
        if (
            Path(result["manifest"]) != base / "design_native_v1.toml"
            or Path(result["provenance"]) != base / "original_source_provenance.json"
            or Path(result["baseline_report"])
            != qualification / "results" / row["staged_id"] / "baseline_report.json"
        ):
            raise ValueError("Qualification paths do not identify the reported staged sources")
        provenance = json.loads(ordinary_file(base, "original_source_provenance.json").read_bytes())
        if (
            provenance["sources"] != row["originals"]
            or provenance["testbench_top"] != row["testbench_top"]
            or provenance["success_marker"] != row["success_marker"]
            or provenance["failure_markers"] != lock["failure_markers"]
        ):
            raise ValueError("Native provenance differs from reviewed upstream lock")
        report = json.loads(
            ordinary_file(
                qualification, f"results/{row['staged_id']}/baseline_report.json"
            ).read_bytes()
        )
        simulation = report["functional_validation"]["testbench_result"]
        design = report["design"]
        native_config = ordinary_file(base, "design_native_v1.toml")
        if (
            design["id"] != row["staged_id"]
            or design["revision"] != lock["revision"]
            or design["manifest"]["sha256"] != sha256(native_config.read_bytes())
            or design["manifest"]["sha256"] != provenance["frozen_sha256"]["design_native_v1.toml"]
        ):
            raise ValueError("Baseline report does not bind the original native manifest")
        rtl_name = Path(row["originals"]["rtl"]["path"]).name
        spec_name = Path(row["originals"]["spec"]["path"]).name
        tb_name = "oracle_entry.v" if "oracle_entry.v" in row["copy_files"] else "testbench.v"
        expected_refs = (
            (design["rtl_files"], rtl_name),
            ([design["specification"]], spec_name),
            (design["testbenches"], tb_name),
            ([simulation["testbench"]], tb_name),
        )
        for refs, name in expected_refs:
            if len(refs) != 1 or refs[0]["sha256"] != row["copy_files"][name]:
                raise ValueError(f"Baseline report does not bind qualified bytes: {name}")
        if tb_name == "oracle_entry.v":
            expected_deps = {
                name: row["copy_files"][name] for name in ("name_adapter.v", "testbench.v")
            }
            if simulation.get("oracle_dependencies") != expected_deps:
                raise ValueError("Baseline report does not bind native oracle dependencies")
        if (
            report["compilation"]["status"] != "PASS"
            or report["functional_validation"]["status"] != "PASS"
            or report["generic_synthesis"]["status"] != "PASS"
            or simulation["testbench"]["top_module"] != row["testbench_top"]
            or simulation["success_marker"] != row["success_marker"]
            or simulation["success_marker_found"] is not True
            or simulation["failure_markers_found"] != []
        ):
            raise ValueError(f"Native baseline report did not pass: {row['design']}")
        for name, digest in row["copy_files"].items():
            data = ordinary_file(base, name).read_bytes()
            if sha256(data) != digest or provenance["frozen_sha256"].get(name) != digest:
                raise ValueError(f"Qualified staged bytes changed: {base / name}")
            for asset in row["originals"].values():
                if Path(asset["path"]).name == name:
                    verify_original(data, asset)
            pending[row["base"] + "/" + name] = data
        pending[row["identity"]] = pending[row["rtl"]]
        for name, digest in row["frozen"].items():
            if name not in pending and sha256(ordinary_file(root, name).read_bytes()) != digest:
                raise ValueError(f"Physical/manifest infrastructure changed: {name}")

    # Preflight every destination before writing any data.
    for name, data in pending.items():
        path = root / name
        if path.resolve() != path or not path.is_relative_to(root):
            raise ValueError(f"Unsafe destination: {path}")
        if path.exists() and (not path.is_file() or path.read_bytes() != data):
            raise ValueError(f"Refusing to overwrite different existing bytes: {path}")
    for name, data in pending.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(data)
    return validate_all(root)


def validate_all(root: Path = ROOT) -> list[dict]:
    rows = read_lock(root)["designs"]
    for row in rows:
        validate_pilot(
            root / row["manifest"],
            testbench_top=row["testbench_top"],
            success_marker=row["success_marker"],
            pins=root / row["pins"],
            root=root,
        )
        if (
            ordinary_file(root, row["identity"]).read_bytes()
            != ordinary_file(root, row["rtl"]).read_bytes()
        ):
            raise ValueError(f"Identity differs from golden: {row['design']}")
    return rows


def identity_commands(rows: list[dict], branch: str) -> list[list[str]]:
    return [
        [
            "gh",
            "workflow",
            "run",
            WORKFLOW,
            "--repo",
            REPOSITORY,
            "--ref",
            branch,
            "-f",
            "candidate_rtl=" + row["identity"],
            "-f",
            "manifest=" + row["manifest"],
            "-f",
            "pins=" + row["pins"],
            "-f",
            "testbench_top=" + row["testbench_top"],
            "-f",
            "success_marker=" + row["success_marker"],
        ]
        for row in rows
    ]


def campaign_commands(rows: list[dict], stamp: str, iterations: int) -> list[list[str]]:
    return [
        [
            sys.executable,
            "-m",
            "agents.run_campaign",
            "run",
            "--manifest",
            row["manifest"],
            "--output-dir",
            f"experiments/native-pilot-campaign-{stamp}/{row['id']}",
            "--testbench-top",
            row["testbench_top"],
            "--success-marker",
            row["success_marker"],
            "--toolchain-config",
            "configs/toolchains/oss_cad_suite.toml",
            "--auto-baseline",
            "--campaign-id",
            f"native-{row['id']}-{stamp}",
            "--seeds",
            "11",
            "--max-iterations",
            str(iterations),
            "--stop-policy",
            "fixed_budget",
            "--feedback-mode",
            "auto",
            "--execute",
            "--allow-remote-model",
            "--physical-pins",
            row["pins"],
            "--physical-github-repo",
            REPOSITORY,
            "--physical-branch",
            f"physical/native-{row['id']}-{stamp}",
            "--physical-allow-git-push",
            "--physical-create-branch",
        ]
        for row in rows
    ]


def git_output(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prep = sub.add_parser("stage")
    prep.add_argument("--qualification-dir", type=Path, required=True)
    sub.add_parser("validate")
    identity = sub.add_parser("identity")
    identity.add_argument("--branch", required=True)
    identity.add_argument("--dispatch", action="store_true")
    campaign = sub.add_parser("campaign-commands")
    campaign.add_argument("--stamp", required=True)
    campaign.add_argument("--iterations", type=int, default=3)
    campaign.add_argument("--design", action="append", default=[])
    args = parser.parse_args()
    if args.action == "stage":
        rows = stage(args.qualification_dir)
    else:
        rows = validate_all()
    if args.action == "identity":
        commands = identity_commands(rows, args.branch)
        if args.dispatch:
            head = git_output("rev-parse", "HEAD")
            remote = git_output("ls-remote", "origin", f"refs/heads/{args.branch}")
            if remote.split() != [head, f"refs/heads/{args.branch}"]:
                raise ValueError("Selected remote branch does not match local HEAD")
            if git_output("status", "--porcelain", "--untracked-files=no"):
                raise ValueError("Commit all tracked changes before dispatch")
            tracked = [
                "rtlbaseline/native_pilot.py",
                "datasets/rtllm_native_pilot_v1/source-lock.json",
            ]
            for row in rows:
                tracked.extend([*row["frozen"], row["identity"]])
            for name in tracked:
                data = subprocess.check_output(["git", "show", f"HEAD:{name}"], cwd=ROOT)
                if data != ordinary_file(ROOT, name).read_bytes():
                    raise ValueError(f"Local bytes differ from committed bytes: {name}")
            for command in commands:
                subprocess.run(command, cwd=ROOT, check=True)
        else:
            print("\n".join(shlex.join(command) for command in commands))
    elif args.action == "campaign-commands":
        if not 1 <= args.iterations <= 30:
            raise ValueError("Choose an attempt budget of 1–30")
        if not args.stamp.isalnum():
            raise ValueError("Stamp must be alphanumeric")
        if set(args.design) - {row["design"] for row in rows}:
            raise ValueError("Unknown design")
        rows = [row for row in rows if not args.design or row["design"] in args.design]
        print(
            "\n".join(shlex.join(c) for c in campaign_commands(rows, args.stamp, args.iterations))
        )
    else:
        print(
            json.dumps(
                [
                    {
                        "design": row["design"],
                        "status": "STATIC_INPUTS_PASS",
                        "identity": row["identity"],
                        "physical_status": "NOT_MEASURED",
                        "physical_caveat": row["physical_caveat"],
                    }
                    for row in rows
                ],
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
