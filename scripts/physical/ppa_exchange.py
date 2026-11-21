"""Hash-preserving exchange of RTLRecipe verification receipts between machines.

No historical absolute artifact paths are rewritten, and foreign verification is
never trusted for physical admission: the local PPA runner re-executes all gates.
The transport itself (e.g. SSH/rsync) must be authenticated independently.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tomllib
from pathlib import Path
from typing import Any
from uuid import uuid4

from scripts.physical import auto_local_ppa as ppa

SCHEMA = "rtlrecipe.ppa_exchange.v1"


def _json(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or symlinked evidence: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Invalid JSON evidence: {path}")
    return value


def _safe_component(value: str) -> str:
    if not isinstance(value, str) or not ppa.CANDIDATE_ID.fullmatch(value):
        raise ValueError(f"Unsafe candidate/design key: {value}")
    return value


def _inside_repo(root: Path, relative: str) -> Path:
    item = Path(relative)
    if item.is_absolute() or ".." in item.parts or not item.parts:
        raise ValueError(f"Not a repository-relative path: {relative}")
    for segment in (root, *[root.joinpath(*item.parts[:i]) for i in range(1, len(item.parts) + 1)]):
        if segment.is_symlink():
            raise ValueError(f"Symlink path forbidden: {segment}")
    target = root / item
    target = target.resolve(strict=True)
    if not target.is_file() or not target.is_relative_to(root):
        raise ValueError(f"Unsafe local reference: {relative}")
    return target


def _current_source_meta(item: ppa.Eligible, repo: Path) -> dict[str, Any]:
    report = _json(item.evaluation)
    source = report.get("request", {}).get("candidate", {}).get("rtl_files", [])
    if len(source) != 1 or source[0].get("sha256") != ppa.digest(item.candidate):
        raise ValueError("Candidate content does not match the source proof")
    if report.get("candidate_id") != item.candidate_id:
        raise ValueError("Candidate ID differs from source proof")
    with item.pins.open("rb") as handle:
        pins = tomllib.load(handle)
    golden_path = _inside_repo(repo, pins["design"]["rtl"])
    golden_sha = ppa.digest(golden_path)
    if golden_sha != pins["design"]["rtl_sha256"]:
        raise ValueError("Pinned golden RTL checksum changed")
    ctx = report.get("request", {}).get("design_context", {})
    golden_refs = ctx.get("golden_rtl_files", [])
    if len(golden_refs) != 1 or golden_refs[0].get("sha256") != golden_sha:
        raise ValueError("Candidate's original proof references another golden RTL")
    return {
        "schema_version": SCHEMA,
        "design_key": item.design_key,
        "candidate_id": item.candidate_id,
        "candidate_sha256": ppa.digest(item.candidate),
        "evaluation_sha256": item.evaluation_sha256,
        "golden_sha256": golden_sha,
        "design_manifest": str(item.manifest.relative_to(repo)),
        "design_manifest_sha256": ppa.digest(item.manifest),
        "physical_pins": str(item.pins.relative_to(repo)),
        "physical_pins_sha256": ppa.digest(item.pins),
        "testbench_top": item.testbench_top,
        "success_marker": item.success_marker,
    }


def _atomic_directory(final: Path, populate) -> bool:
    """Publish a complete directory atomically; never overwrite existing data."""
    if final.exists():
        return False
    final.parent.mkdir(parents=True, exist_ok=True)
    temp = final.with_name(f".{final.name}.tmp-{uuid4().hex}")
    temp.mkdir()
    try:
        populate(temp)
        temp.rename(final)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    return True


def export_verified(*, repo: Path, results_root: Path, plan: dict, outbox: Path) -> dict[str, int]:
    """Export all eligible attempts (not only synthesized winners)."""
    repo = repo.resolve(strict=True)
    if not results_root.is_dir():
        # The cluster experiment might still be queued; this is not an error.
        return {"verified": 0, "exported": 0, "root_missing": True}
    previous = ppa.REPO
    ppa.REPO = repo
    try:
        items = ppa.scan(results_root, plan)
    finally:
        ppa.REPO = previous
    written = 0
    for item in items:
        meta = _current_source_meta(item, repo)
        target = (
            outbox
            / _safe_component(item.design_key)
            / (_safe_component(item.candidate_id) + "-" + meta["candidate_sha256"][:16])
        )
        source_proposal = item.candidate.parent / "proposal.json"
        if source_proposal.is_file():
            if source_proposal.is_symlink():
                raise ValueError("Symlinked proposal is not allowed")
            meta["proposal_sha256"] = ppa.digest(source_proposal)

        def create(temp: Path) -> None:
            shutil.copyfile(item.candidate, temp / "candidate.v")
            shutil.copyfile(item.evaluation, temp / "evaluation.json")
            if "proposal_sha256" in meta:
                shutil.copyfile(source_proposal, temp / "proposal.json")
            (temp / "manifest.json").write_text(
                json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            (temp / "zz_READY").write_text(ppa.digest(temp / "manifest.json") + "\n")

        if _atomic_directory(target, create):
            written += 1
        else:
            if verify_package(target, repo=repo, local_design=False) != meta:
                raise ValueError("Existing export disagrees with current immutable evidence")
    return {"verified": len(items), "exported": written}


def verify_package(package: Path, *, repo: Path, local_design: bool = True) -> dict:
    if package.is_symlink():
        raise ValueError("Symlink exchange package")
    meta = _json(package / "manifest.json")
    ready = package / "zz_READY"
    if (
        ready.is_symlink()
        or not ready.is_file()
        or ready.read_text().strip() != ppa.digest(package / "manifest.json")
    ):
        raise ValueError("Exchange package is incomplete or its manifest was changed")
    if meta.get("schema_version") != SCHEMA:
        raise ValueError("Unsupported exchange schema")
    _safe_component(meta["design_key"])
    _safe_component(meta["candidate_id"])
    if package.parent.name != meta["design_key"]:
        raise ValueError("Exchange package is in the wrong design directory")
    if package.name != f"{meta['candidate_id']}-{meta['candidate_sha256'][:16]}":
        raise ValueError("Package identity or directory name mismatch")
    for name, expected in (
        ("candidate.v", "candidate_sha256"),
        ("evaluation.json", "evaluation_sha256"),
        ("proposal.json", "proposal_sha256"),
    ):
        if name == "proposal.json" and expected not in meta:
            continue
        path = package / name
        if path.is_symlink() or not path.is_file() or ppa.digest(path) != meta[expected]:
            raise ValueError(f"Exchange evidence changed: {name}")
    report = _json(package / "evaluation.json")
    source = report.get("request", {}).get("candidate", {}).get("rtl_files", [])
    golden = report.get("request", {}).get("design_context", {}).get("golden_rtl_files", [])
    if (
        report.get("candidate_id") != meta["candidate_id"]
        or report.get("overall_status") not in {"VERIFIED", "ELIGIBLE"}
        or report.get("formal_equivalence", {}).get("status") != "PROVED"
        or len(source) != 1
        or source[0].get("sha256") != meta["candidate_sha256"]
        or len(golden) != 1
        or golden[0].get("sha256") != meta["golden_sha256"]
        or not all(report.get("stages", {}).get(k, {}).get("status") == "PASS" for k in ppa.GATES)
    ):
        raise ValueError("Exchange package has no matching proven source candidate")
    if local_design:
        repo = repo.resolve(strict=True)
        for key, hashkey in (
            ("design_manifest", "design_manifest_sha256"),
            ("physical_pins", "physical_pins_sha256"),
        ):
            if ppa.digest(_inside_repo(repo, meta[key])) != meta[hashkey]:
                raise ValueError(f"Local {key} differs from cluster source")
        pins_path = _inside_repo(repo, meta["physical_pins"])
        with pins_path.open("rb") as f:
            pins = tomllib.load(f)
        if ppa.digest(_inside_repo(repo, pins["design"]["rtl"])) != meta["golden_sha256"]:
            raise ValueError("Local golden RTL differs from cluster proof")
    return meta


def imported_candidates(*, repo: Path, incoming: Path, plan: dict) -> list[ppa.Eligible]:
    """Discovery of transported proofs without editing absolute historical paths."""
    root = repo.resolve(strict=True)
    designs = ppa._config_map(plan)
    items: list[ppa.Eligible] = []
    seen: set[tuple[str, str]] = set()
    if not incoming.exists():
        return []
    for package in sorted(incoming.glob("*/*")):
        if not package.is_dir() or package.is_symlink():
            continue
        meta = verify_package(package, repo=root)
        design = designs.get(meta["design_key"])
        if design is None:
            continue
        if (
            meta["design_manifest"] != design["manifest"]
            or meta["physical_pins"] != design["physical_pins"]
            or meta["testbench_top"] != design["testbench_top"]
            or meta["success_marker"] != design["success_marker"]
        ):
            raise ValueError("Configured physical design differs from imported receipt")
        key = (meta["design_key"], meta["candidate_id"])
        if key in seen:
            raise ValueError("Repeated imported candidate identity")
        seen.add(key)
        items.append(
            ppa.Eligible(
                design_key=meta["design_key"],
                candidate_id=meta["candidate_id"],
                trial=package,
                candidate=package / "candidate.v",
                evaluation=package / "evaluation.json",
                evaluation_sha256=meta["evaluation_sha256"],
                manifest=_inside_repo(root, meta["design_manifest"]),
                pins=_inside_repo(root, meta["physical_pins"]),
                testbench_top=meta["testbench_top"],
                success_marker=meta["success_marker"],
            )
        )
    return items


def import_exchange(*, repo: Path, inbox: Path, destination: Path) -> dict[str, int]:
    """Copy proof receipts under local checkout, validate before publishing."""
    repo = repo.resolve(strict=True)
    dest = destination.resolve()
    if not dest.is_relative_to(repo) or dest == repo:
        raise ValueError("Import destination must be inside the local PPA worktree")
    seen = 0
    new = 0
    for source in sorted(inbox.glob("*/*")):
        if not source.is_dir() or source.is_symlink() or not (source / "zz_READY").is_file():
            continue
        meta = verify_package(source, repo=repo)
        target = dest / _safe_component(meta["design_key"]) / source.name
        seen += 1
        if target.exists() and _json(target / "manifest.json") != meta:
            raise ValueError("Cannot overwrite candidate with changed historical evidence")
        if _atomic_directory(
            target,
            lambda temp: [
                shutil.copyfile(source / name, temp / name)
                for name in (
                    "manifest.json",
                    "candidate.v",
                    "evaluation.json",
                    "proposal.json",
                    "zz_READY",
                )
                if (source / name).is_file()
            ],
        ):
            new += 1
        # Revalidate the *installed* package, catching incomplete or replaced files.
        verify_package(target, repo=repo)
    return {"packages": seen, "imported": new}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export", help="Export verified candidates from cluster")
    exp.add_argument("--source-repo", type=Path, required=True)
    exp.add_argument("--results-root", type=Path, required=True)
    exp.add_argument("--config", type=Path, required=True)
    exp.add_argument("--outbox", type=Path, required=True)
    imp = sub.add_parser("import", help="Import foreign proof receipts on local Mac")
    imp.add_argument("--repo", type=Path, required=True)
    imp.add_argument("--inbox", type=Path, required=True)
    imp.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "export":
        result = export_verified(
            repo=args.source_repo,
            results_root=args.results_root,
            plan=ppa._read_settings(args.config),
            outbox=args.outbox,
        )
    else:
        result = import_exchange(repo=args.repo, inbox=args.inbox, destination=args.destination)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
