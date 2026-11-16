"""Export one hash-checked paired-ORFS result to an audit CSV row.

This is a provisional measurement export, NOT proof that the full agentic
EvaluationEngine replay succeeded. The latter is required for paper-primary
outcomes and is a separate provenance gate.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

MEASURES = (
    "final_stdcell_area_um2",
    "setup_wns_ns",
    "hold_wns_ns",
    "estimated_fmax_mhz",
    "estimated_power_mw",
)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(comparison: Path, out: Path, *, dataset: str, role: str) -> dict:
    """Read original bundle, verify binding hashes, refuse incomplete metrics."""
    comparison = comparison.resolve(strict=True)
    if comparison.name != "comparison.json" or comparison.parent.name != "physical-evidence":
        raise ValueError("Expected the original physical-evidence/comparison.json")
    bundle = comparison.parent
    paired = json.loads(comparison.read_text())
    inputs_file = bundle / "inputs.json"
    verification_file = bundle / "verification" / "verification.json"
    inputs = json.loads(inputs_file.read_text())
    verification = json.loads(verification_file.read_text())
    if (
        paired.get("manifest_sha256") != sha(inputs_file)
        or paired.get("verification_sha256") != sha(verification_file)
        or paired.get("status") != "PASS"
        or inputs.get("status") != "PREPARED"
        or verification.get("status") != "PASS"
        or paired.get("design_id") != inputs.get("design_id")
        or paired.get("candidate_rtl_sha256") != inputs.get("candidate_rtl_sha256")
        or paired.get("golden_rtl_sha256") != inputs.get("golden_rtl_sha256")
        or verification.get("candidate_sha256") != paired.get("candidate_rtl_sha256")
        or verification.get("golden_sha256") != paired.get("golden_rtl_sha256")
        or not isinstance(verification.get("stages"), dict)
        or any(
            verification["stages"].get(stage, {}).get("status") != "PASS"
            for stage in (
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "generic_synthesis",
            )
        )
    ):
        raise ValueError("Missing or mismatched original physical verification evidence")
    record = {
        "dataset": dataset,
        "role": role,
        "design_id": paired["design_id"],
        "physical_run_id": paired["run_id"],
        "physical_repo_commit": paired["repo_commit"],
        "candidate_sha256": paired["candidate_rtl_sha256"],
        "golden_sha256": paired["golden_rtl_sha256"],
        "settings_sha256": paired["settings_sha256"],
        "comparison_sha256": sha(comparison),
        "verification_sha256": sha(verification_file),
        "proof_status": "PASS",
        "physical_status": "PASS",
        "paper_inference_status": "PROVISIONAL_REQUIRES_INDEPENDENT_REPLAY",
    }
    if not str(record["physical_run_id"]).isdigit() or len(record["physical_repo_commit"]) != 40:
        raise ValueError("Missing physical GitHub run provenance")
    for key in MEASURES:
        metric = paired.get("metrics", {}).get(key)
        if not isinstance(metric, dict) or metric.get("status") != "COMPARABLE":
            raise ValueError(f"Incomplete matched PPA metric: {key}")
        values = [metric.get(field) for field in ("baseline", "candidate", "absolute_change")]
        if any(
            not isinstance(v, (float, int)) or isinstance(v, bool) or not math.isfinite(v)
            for v in values
        ):
            raise ValueError(f"Invalid measurement for {key}")
        if not math.isclose(values[1] - values[0], values[2], abs_tol=1e-8, rel_tol=1e-8):
            raise ValueError(f"Inconsistent PPA delta: {key}")
        for field, value in zip(("baseline", "candidate", "delta"), values):
            record[f"{key}_{field}"] = value
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(record))
        writer.writeheader()
        writer.writerow(record)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument(
        "--role", choices=("expert_positive_control", "agent_candidate"), required=True
    )
    args = parser.parse_args()
    record = export(args.comparison, args.output, dataset=args.dataset, role=args.role)
    print(json.dumps({"status": record["paper_inference_status"], "output": str(args.output)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
