"""Import and validate Experiment A's frozen, generic-only Counter12 baseline.

Downloads only existing GitHub evidence. This module never reads inference keys,
calls a model, publishes RTL, or treats generic cells as physical measurements.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
import zipfile
from pathlib import Path

from rtlbaseline.config import load_design

REPOSITORY = "belsguidetotech/RTLOpt"
RUN_ID = 44145473400
ARTIFACT_ID = 14357450044
SOURCE_SHA = "b9b71e513093ef122f73dbcbaf7766aa48dbfe60"
ARCHIVE_SHA = "fcff39008425fa3a9e6e6ebda93f1646b2d1c56ca2b7db50935f9b3aaf4a7cd5"
REPORT_SHA = "f02e80b68b6682da46945e4cb98df4886d105cee813830d3dd7f2882d22fda9d"
MANIFEST = Path("benchmarks/open_source/rtllm/counter_12/design.toml")
REFERENCE = Path("research/results/dac_sonnet_glm/experiment_a_20261117/reference")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_baseline_inputs(repo: Path, manifest: Path, baseline: Path) -> dict:
    """Bind recorded baseline inputs to current bytes, allowing relocated paths."""
    return _validate_record(repo, manifest, json.loads(baseline.read_text()))


def _validate_record(repo: Path, manifest: Path, report: dict) -> dict:
    repo = repo.resolve()
    design = load_design(manifest if manifest.is_absolute() else repo / manifest)
    recorded = report.get("design", {})
    identity = recorded.get("design_id", recorded.get("id"))
    if identity != design.design_id or recorded.get("top_module") != design.top_module:
        raise ValueError("Baseline design identity mismatch")
    validated = {}

    def check(label, entry, actual):
        if actual is None:
            if entry is not None:
                raise ValueError(f"Baseline {label} unexpectedly present")
            return
        if not actual.is_relative_to(repo) or not isinstance(entry, dict):
            raise ValueError(f"Missing or unsafe baseline input: {label}")
        current = _sha(actual.read_bytes())
        if entry.get("sha256") != current:
            raise ValueError(f"Baseline input hash mismatch: {label}")
        validated[str(actual.relative_to(repo))] = current

    check("manifest", recorded.get("manifest"), design.manifest_path)
    for label in ("specification", "constraints", "workload"):
        check(label, recorded.get(label), getattr(design, label))
    for label in ("rtl_files", "testbenches"):
        actual = getattr(design, label)
        entries = recorded.get(label)
        if not isinstance(entries, list) or len(entries) != len(actual):
            raise ValueError(f"Baseline {label} input count mismatch")
        for index, (entry, path) in enumerate(zip(entries, actual, strict=True)):
            check(f"{label}[{index}]", entry, path)
    return validated


def _github(path: str) -> bytes:
    return subprocess.run(
        ["gh", "api", f"repos/{REPOSITORY}/{path}"],
        capture_output=True,
        check=True,
        timeout=120,
    ).stdout


def import_baseline(repo: Path, output: Path, *, github=_github) -> dict:
    """Verify an immutable archive, then retain only Counter12 textual evidence."""
    metadata = json.loads(github(f"actions/artifacts/{ARTIFACT_ID}"))
    run = metadata.get("workflow_run", {})
    if (
        metadata.get("id") != ARTIFACT_ID
        or metadata.get("digest") != f"sha256:{ARCHIVE_SHA}"
        or metadata.get("expired") is not False
        or run.get("id") != RUN_ID
        or run.get("head_sha") != SOURCE_SHA
    ):
        raise ValueError("Frozen baseline artifact provenance mismatch or expired")
    archive = github(f"actions/artifacts/{ARTIFACT_ID}/zip")
    if _sha(archive) != ARCHIVE_SHA:
        raise ValueError("Frozen baseline archive digest mismatch")
    files = {}
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        for member in source.infolist():
            path = Path(member.filename)
            if path.parts[:2] != ("reference", "counter_12") or len(path.parts) != 3:
                continue
            if path.suffix not in {".json", ".log", ".ys"}:
                continue
            if member.file_size > 2_000_000 or path.name in files:
                raise ValueError("Invalid frozen baseline archive member")
            files[path.name] = source.read(member)
    if _sha(files.get("baseline_report.json", b"")) != REPORT_SHA:
        raise ValueError("Frozen Counter12 report digest mismatch")
    # Check input provenance before writing any imported files.
    report = json.loads(files["baseline_report.json"])
    if (
        report.get("physical_ppa", {}).get("status") != "NOT_MEASURED"
        or report.get("generic_synthesis", {}).get("status") != "PASS"
    ):
        raise ValueError("Unexpected generic baseline status")
    inputs = _validate_record(repo, MANIFEST, report)
    if output.is_symlink():
        raise ValueError("Baseline evidence directory symlink refused")
    output.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        target = output / name
        if target.exists():
            if target.is_symlink() or target.read_bytes() != data:
                raise ValueError(f"Existing baseline evidence differs: {name}")
        else:
            target.write_bytes(data)
    provenance = {
        "kind": "IMPORTED_COUNTER12_GENERIC_BASELINE_NOT_PHYSICAL_PPA",
        "source_run_url": f"https://github.com/{REPOSITORY}/actions/runs/{RUN_ID}",
        "source_commit": SOURCE_SHA,
        "source_artifact_id": ARTIFACT_ID,
        "source_artifact_name": "dac-sonnet-glm-four-golden-reference-baselines",
        "archive_sha256": ARCHIVE_SHA,
        "archive_digest_verified": True,
        "baseline_sha256": REPORT_SHA,
        "validated_input_hashes": inputs,
        "evidence_sha256": {name: _sha(data) for name, data in sorted(files.items())},
        "physical_ppa_status": "NOT_MEASURED",
        "note": "Paired scoring must independently rerun golden and candidate using pinned ORFS.",
    }
    encoded = (json.dumps(provenance, indent=2, sort_keys=True) + "\n").encode()
    target = output / "import_provenance.json"
    if target.exists() and (target.is_symlink() or target.read_bytes() != encoded):
        raise ValueError("Existing import provenance differs")
    if not target.exists():
        target.write_bytes(encoded)
    return provenance


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, default=REFERENCE)
    args = parser.parse_args()
    print(json.dumps(import_baseline(args.repo.resolve(), args.output), sort_keys=True))


if __name__ == "__main__":
    main()
