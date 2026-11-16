"""Stage a pinned RTL-OPT FSM benchmark in RTLOpt/RTLRecipe, without running EDA.

The upstream dataset remains untouched. This command only materializes a frozen,
reviewable baseline, normalized expert positive control, independent testbench,
SDC/config and ORFS pin file. No claimed physical evidence is created.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import tomllib
from pathlib import Path

UPSTREAM_REVISION = "25e4bbe052f02fde7f34eb8c3e37a7656e7dce20"
ORFS_REVISION = "64939f3717ad7c694199ba04cb98924b98022868"
ORFS_IMAGE = "openroad/orfs@sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347"
# Taken from the validated Counter12 physical-evidence/inputs.json record for
# the same ORFS commit, platform and technology corner; independently checked
# again by orfs_pair._pins when the pinned ORFS checkout is present.
SKY130_LIB_SHA256 = "ec0e1067a35c8bf20b11e58d1e8ac53326067e4dac84a125cc1b917a3518d0d9"
DESIGN_REL = Path("benchmarks/open_source/rtlopt/fsm")
PHYSICAL_REL = Path("physical/openroad/rtlopt_fsm")
PINS_REL = Path("configs/toolchains/rtlopt_fsm_orfs.toml")


class StageError(ValueError):
    """Input provenance or immutable output was rejected."""


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise StageError(f"Expected JSON object: {path}")
    return value


def git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise StageError("Cannot validate upstream Git state") from exc


def safe_source(root: Path, rel: str, digest: str) -> Path:
    path = Path(rel)
    if path.is_absolute() or ".." in path.parts or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise StageError("Unsafe source path or SHA")
    source = root / path
    if source.is_symlink() or not source.is_file() or not source.resolve().is_relative_to(root):
        raise StageError(f"Source escapes frozen dataset: {rel}")
    if sha(source) != digest:
        raise StageError(f"Frozen source digest changed: {rel}")
    return source


def validate_onboarding(dataset: Path, inventory: Path, receipt: Path) -> tuple[bytes, bytes, dict]:
    if git(dataset, "rev-parse", "HEAD") != UPSTREAM_REVISION:
        raise StageError("RTL-OPT is not at the frozen upstream revision")
    if git(dataset, "status", "--porcelain", "--untracked-files=normal"):
        raise StageError("RTL-OPT checkout has uncommitted or untracked files")
    report = load_json(receipt)
    indexed = load_json(inventory)
    if (
        indexed.get("dataset") != "RTL-OPT"
        or indexed.get("upstream_git_revision") != UPSTREAM_REVISION
        or report.get("design") != "fsm"
        or report.get("upstream_git_revision") != UPSTREAM_REVISION
        or report.get("inventory_sha256") != sha(inventory)
        or report.get("formal_equivalence") != "PROVED"
        or report.get("status") != "FORMAL_PROVED_PHYSICAL_BLOCKED"
        or report.get("proof_authority") != "STANDARD_EQY"
    ):
        raise StageError("FSM onboarding receipt does not certify the pinned baseline/expert pair")
    if report.get("compilation", {}).get("baseline", {}).get("status") != "PASS" or (
        report.get("compilation", {}).get("expert", {}).get("status") != "PASS"
    ):
        raise StageError("FSM source/expert compilation evidence is incomplete")
    formal = report.get("formal", {})
    proof_dir = Path(formal.get("eqy_output_directory", "/NONEXISTENT"))
    if (
        formal.get("status") != "PASS"
        or not (proof_dir / "PASS").is_file()
        or (proof_dir / "FAIL").exists()
    ):
        raise StageError("FSM EQY proof artifacts are missing or not PASS")
    gold = report["source"]
    expert = report["expert"]
    normalized = report["normalization"]
    original = safe_source(dataset, gold["path"], gold["sha256"])
    safe_source(dataset, expert["path"], expert["sha256"])
    derived = Path(normalized["derived_path"])
    if (
        derived.is_symlink()
        or not derived.is_file()
        or sha(derived) != normalized["derived_sha256"]
    ):
        raise StageError("Normalized expert was changed since formal proof")
    if normalized.get("kind") != "TOP_MODULE_DECLARATION_ONLY" or (
        normalized.get("original_expert_sha256") != expert["sha256"]
    ):
        raise StageError("Unreviewed RTL normalization operation")
    if gold.get("top") != "fsm" or expert.get("top") != "fsm_ref":
        raise StageError("Unexpected FSM top-level identities")
    if not re.search(r"(?m)^\s*module\s+fsm\b", derived.read_text()):
        raise StageError("Normalized expert must expose top module fsm")
    return original.read_bytes(), derived.read_bytes(), report


def make_pins(counter12_pins: dict, golden_sha: str) -> str:
    if (
        counter12_pins.get("source", {}).get("commit") != ORFS_REVISION
        or counter12_pins.get("container", {}).get("image") != ORFS_IMAGE
        or counter12_pins.get("technology", {}).get("corner") != "tt_025C_1v80"
        or counter12_pins.get("physical", {}).get("platform") != "sky130hd"
        or counter12_pins.get("technology", {}).get("liberty_relative_path")
        != "flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
        or counter12_pins.get("technology", {}).get("liberty_sha256", SKY130_LIB_SHA256)
        != SKY130_LIB_SHA256
    ):
        raise StageError("Counter12 validated ORFS technology pins differ; review before porting")
    return f'''schema_version = "1.0"
[source]
repository = "https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts.git"
commit = "{ORFS_REVISION}"
[container]
image = "{ORFS_IMAGE}"
[design]
id = "rtlopt_fsm"
top_module = "fsm"
rtl = "{DESIGN_REL}/fsm.v"
rtl_sha256 = "{golden_sha}"
config = "{PHYSICAL_REL}/config.mk"
constraints = "{PHYSICAL_REL}/constraint.sdc"
[physical]
platform = "sky130hd"
flow_variant = "base"
clock_period_ns = 10.0
[technology]
corner = "tt_025C_1v80"
liberty_relative_path = "flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
liberty_sha256 = "{SKY130_LIB_SHA256}"
'''


def prepare(
    *,
    repo: Path,
    dataset: Path,
    inventory: Path,
    onboarding: Path,
    execute: bool = False,
) -> dict:
    root = repo.resolve(strict=True)
    upstream = dataset.resolve(strict=True)
    inventory = inventory.resolve(strict=True)
    onboarding = onboarding.resolve(strict=True)
    gold, expert, report = validate_onboarding(upstream, inventory, onboarding)
    template = Path(__file__).resolve().parent / "templates" / "rtlopt_fsm"
    template_files = ["fsm_tb.v", "config.mk", "constraint.sdc", "spec.md"]
    for name in template_files:
        if not (template / name).is_file():
            raise StageError(f"Missing benchmark template: {name}")
    with (root / "configs/toolchains/openroad_orfs.toml").open("rb") as handle:
        counter12_pins = tomllib.load(handle)
    pins = make_pins(counter12_pins, hashlib.sha256(gold).hexdigest())
    dest = {
        DESIGN_REL / "fsm.v": gold,
        DESIGN_REL / "expert.v": expert,
        DESIGN_REL / "fsm_tb.v": (template / "fsm_tb.v").read_bytes(),
        DESIGN_REL / "spec.md": (template / "spec.md").read_bytes(),
        DESIGN_REL / "upstream_LICENSE.txt": (upstream / "LICENSE").read_bytes(),
        PHYSICAL_REL / "config.mk": (template / "config.mk").read_bytes(),
        PHYSICAL_REL / "constraint.sdc": (template / "constraint.sdc").read_bytes(),
        PINS_REL: pins.encode("utf-8"),
    }
    if b"MIT License" not in dest[DESIGN_REL / "upstream_LICENSE.txt"]:
        raise StageError("Dataset license needs manual review")
    manifest = f'''[design]
id = "rtlopt_fsm"
source = "RTL-OPT"
source_kind = "open_source"
top_module = "fsm"
revision = "{UPSTREAM_REVISION}"
[files]
rtl = ["fsm.v"]
specification = "spec.md"
testbenches = ["fsm_tb.v"]
'''
    # Physical constraints are independently bound by the pinned ORFS TOML.
    # The design manifest only refers to files inside its own design folder.
    dest[DESIGN_REL / "design.toml"] = manifest.encode("utf-8")
    record = {
        "schema_version": "1.0",
        "status": "STAGED_NOT_EVALUATED",
        "system": "RTLRecipe",
        "dataset": "RTL-OPT",
        "dataset_commit": UPSTREAM_REVISION,
        "source_onboarding_sha256": sha(onboarding),
        "inventory_sha256": sha(inventory),
        "eqy_pass_sha256": sha(Path(report["formal"]["eqy_output_directory"]) / "PASS"),
        "copied_files": {str(k): hashlib.sha256(v).hexdigest() for k, v in sorted(dest.items())},
        "physical_status": "NOT_EXECUTED",
        "expert_is_positive_control": True,
    }
    dest[DESIGN_REL / "source_provenance.json"] = (
        json.dumps(record, sort_keys=True, indent=2) + "\n"
    ).encode()
    if any((root / k).exists() or (root / k).is_symlink() for k in dest):
        raise StageError("One or more staged paths already exist; do not overwrite")
    if execute:
        for relative, contents in dest.items():
            selected = root / relative
            selected.parent.mkdir(parents=True, exist_ok=True)
            with selected.open("xb") as handle:
                handle.write(contents)
    return {
        "status": "STAGED_NOT_EVALUATED" if execute else "READY_TO_STAGE",
        "design": "rtlopt_fsm",
        "files": len(dest),
        "upstream_revision": UPSTREAM_REVISION,
        "pins_sha256": hashlib.sha256(pins.encode("utf-8")).hexdigest(),
        "physical_status": "NOT_EXECUTED",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--onboarding", required=True, type=Path)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        result = prepare(
            repo=args.repo,
            dataset=args.dataset_root,
            inventory=args.inventory,
            onboarding=args.onboarding,
            execute=args.execute,
        )
    except (StageError, OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
