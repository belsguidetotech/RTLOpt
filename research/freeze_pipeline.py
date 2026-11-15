"""Freeze a reproducibility checkpoint for an already verified RTLOpt physical run.

This does not reproduce the run or imply PPA gains. It verifies evaluation
and comparison evidence via research.collect, checks that the selected source
files match local Git HEAD, and writes an immutable hash manifest. API keys,
.env files, large raw artifact contents and untracked experiments are excluded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from research.collect import collect

# The execution-critical source and reproducibility settings. A new adapter
# must extend this list rather than silently omit its implementation.
TRACKED_INPUTS = (
    ".github/workflows/counter12-candidate-ppa.yml",
    "agents/coordinator.py",
    "agents/designer.py",
    "agents/evaluation_engine.py",
    "agents/evaluator.py",
    "agents/inference/client.py",
    "agents/learner.py",
    "agents/learning_engine.py",
    "agents/provenance.py",
    "agents/run_designer.py",
    "agents/schemas.py",
    "agents/physical_automation.py",
    "agents/physical_evidence.py",
    "agents/physical_feedback.py",
    "agents/physical_selection.py",
    "agents/run_campaign.py",
    "configs/toolchains/openroad_orfs.toml",
    "configs/toolchains/oss_cad_suite.toml",
    "rtlbaseline/backends/orfs_pair.py",
    "scripts/physical/attach_evaluation.py",
    "scripts/physical/automate_candidate.py",
    "scripts/physical/replay_evaluation.py",
    "research/audit_feedback_chain.py",
    "research/collect.py",
    "research/freeze_pipeline.py",
    "scripts/physical/verify_candidate.py",
    "pyproject.toml",
    "uv.lock",
)


class FreezeError(ValueError):
    """Evidence or Git source state does not permit a trustworthy freeze."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(repo: Path, *args: str) -> bytes:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise FreezeError(f"Git source verification failed: {' '.join(args)}") from exc


def freeze_pipeline(
    *,
    repo_root: Path,
    manifest: Path,
    baseline: Path,
    evaluation: Path,
    comparison: Path,
    extra_tracked: tuple[str, ...] = (),
) -> dict[str, Any]:
    repo = repo_root.resolve(strict=True)
    try:
        head = _git(repo, "rev-parse", "HEAD").decode().strip()
        frozen = {}
        for rel in (*TRACKED_INPUTS, *extra_tracked):
            src = repo / rel
            if not src.is_file() or src.is_symlink() or not src.resolve().is_relative_to(repo):
                raise FreezeError(f"Required source file missing/unsafe: {rel}")
            current = src.read_bytes()
            committed = _git(repo, "show", f"HEAD:{rel}")
            if current != committed:
                raise FreezeError(f"Uncommitted execution-critical source: {rel}")
            frozen[rel] = _sha256(current)
        for input_path in (manifest, baseline, evaluation, comparison):
            if input_path.is_symlink() or not input_path.is_file():
                raise FreezeError(f"Missing or symlinked research input: {input_path}")
        row = collect(
            evaluation=evaluation,
            comparison=comparison,
            trial_id="checkpoint-evidence",
            split="pilot",
            method="frozen-pipeline",
        )
        if (
            row["formal_status"] != "PROVED"
            or row["physical_status"] != "PASS"
            or row["overall_status"] != "ELIGIBLE"
        ):
            raise FreezeError("Frozen physical evidence is not formally verified and eligible")
        comparison_obj = json.loads(comparison.read_text(encoding="utf-8"))
        if row["physical_run_id"] != str(comparison_obj.get("run_id")):
            raise FreezeError("Research record differs from physical run")
        return {
            "schema_version": "1.0",
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "status": "AUDITED_SNAPSHOT",
            "meaning": (
                "Committed source snapshot and internally consistent physical evidence; "
                "not a claim of bit-for-bit reproduction or optimization improvement"
            ),
            "orchestrator_source_commit": head,
            "physical_execution_commit": comparison_obj.get("repo_commit"),
            "physical_run_id": row["physical_run_id"],
            "design_id": row["design_id"],
            "candidate_id": row["candidate_id"],
            "physical_selection": row["physical_selection"],
            "power_basis": row["power_basis"],
            "python_version_of_freezer": sys.version.split()[0],
            "tracked_source_sha256": frozen,
            "evidence": {
                "design_manifest": {
                    "path": str(manifest.resolve()),
                    "sha256": _sha256(manifest.read_bytes()),
                },
                "baseline_report": {
                    "path": str(baseline.resolve()),
                    "sha256": _sha256(baseline.read_bytes()),
                },
                "evaluation": {
                    "path": str(evaluation.resolve()),
                    "sha256": row["evaluation_sha256"],
                },
                "comparison": {
                    "path": str(comparison.resolve()),
                    "sha256": row["comparison_sha256"],
                },
                "candidate_sha256": row["candidate_sha256"],
            },
            "report": {
                "formal_status": row["formal_status"],
                "physical_status": row["physical_status"],
                "ppa_metrics": row["ppa_metrics"],
            },
        }
    except FreezeError:
        raise
    except (KeyError, ValueError, OSError) as exc:
        raise FreezeError(f"Failed to freeze verified evidence: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--baseline-report", required=True, type=Path)
    parser.add_argument("--evaluation", required=True, type=Path)
    parser.add_argument("--comparison", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    record = freeze_pipeline(
        repo_root=args.repo,
        manifest=args.manifest,
        baseline=args.baseline_report,
        evaluation=args.evaluation,
        comparison=args.comparison,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")
    print(
        json.dumps(
            {
                "status": record["status"],
                "run_id": record["physical_run_id"],
                "selection": record["physical_selection"],
                "output": str(args.output),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
