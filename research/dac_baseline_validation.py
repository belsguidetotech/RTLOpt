"""Strict, portable golden-baseline admission for Experiment D.

Reports imported from another runner are checked by bytes, never by that
runner's absolute paths. A local baseline does not certify routed PPA; every
candidate still requires a matched baseline implementation in its paired run.
"""

from __future__ import annotations

import argparse
import json
import tomllib
from pathlib import Path

from agents.schemas import BaselineReport
from rtlbaseline.backends.base import sha256_file
from rtlbaseline.config import load_design
from scripts.physical.verify_candidate import validate_design_contract

BENCHES = {
    "counter_12": ("counter_12_tb", "Your Design Passed"),
    "rtlopt_mac": ("rtlopt_mac_tb", "RTLRECIPE_MAC_PASS"),
    "rtlopt_alu64": ("rtlopt_alu64_tb", "RTLRECIPE_ALU64_PASS"),
    "rtlopt_fsm": ("rtlopt_fsm_tb", "RTLRECIPE_FSM_PASS"),
}


def validate_baseline(repo: Path, design: dict, baseline: Path, expected_sha256: str) -> dict:
    """Admit an authorized report only if all frozen local inputs and gates match."""
    if baseline.is_symlink() or sha256_file(baseline) != expected_sha256:
        raise ValueError("Baseline SHA-256 is not the operator-authorized digest")
    report = json.loads(baseline.read_text())
    BaselineReport.model_validate(report)
    contract = validate_design_contract(
        repo, manifest_path=design["manifest"], pins_file=design["physical_profile"]
    )
    config = load_design(repo / design["manifest"])
    recorded = report["design"]
    if (
        recorded.get("id") != design["id"]
        or recorded.get("top_module") != config.top_module
        or recorded.get("source") != config.source
        or recorded.get("revision") != config.source_revision
    ):
        raise ValueError("Baseline design identity/source revision differs from frozen design")

    def check_ref(ref, path):
        if path is None:
            if ref is not None:
                raise ValueError("Baseline has an unexpected reference input")
        elif not isinstance(ref, dict) or ref.get("sha256") != sha256_file(path):
            raise ValueError("Baseline reference input hash mismatch")

    check_ref(recorded.get("manifest"), config.manifest_path)
    for field in ("rtl_files", "testbenches"):
        paths = getattr(config, field)
        refs = recorded.get(field)
        if not isinstance(refs, list) or len(refs) != len(paths):
            raise ValueError("Baseline reference input list mismatch")
        for ref, path in zip(refs, paths, strict=True):
            check_ref(ref, path)
    for field in ("specification", "constraints", "workload"):
        check_ref(recorded.get(field), getattr(config, field))
    for field in ("compilation", "functional_validation", "generic_synthesis"):
        if report[field].get("status") != "PASS":
            raise ValueError("Baseline local correctness/synthesis gate did not pass")
    simulation = report["functional_validation"].get("testbench_result", {})
    top, _ = BENCHES[design["id"]]
    if (
        simulation.get("status") != "PASS"
        or simulation.get("success_marker_found") is not True
        or simulation.get("failure_markers_found") != []
        or simulation.get("testbench", {}).get("top_module") != top
        or simulation.get("testbench", {}).get("sha256") != contract["testbench_sha256"]
    ):
        raise ValueError("Baseline lacks matching self-checking simulation evidence")
    for field in ("compilation", "generic_synthesis"):
        stage = report[field]
        if stage.get("top_module") != config.top_module or [
            ref.get("sha256") for ref in stage.get("rtl_files", [])
        ] != [sha256_file(path) for path in config.rtl_files]:
            raise ValueError("Baseline tool stage used different RTL")
    return {
        "baseline_sha256": expected_sha256,
        "contract": contract,
        "local_gates": "PASS",
        "reported_physical_status": report["physical_ppa"].get("status"),
        "physical_scoring_policy": "REBUILD_MATCHED_BASELINE_AND_CANDIDATE_IN_SAME_PAIRED_RUN",
        "baseline_physical_metrics_admitted": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--baseline-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    plan = tomllib.loads(args.plan.read_text())
    audit = json.loads((args.baseline_root / "baseline_input_audit.json").read_text())
    rows = {row["design_id"]: row for row in audit["designs"]}
    result = {
        "kind": "EXPERIMENT_D_REFERENCE_INPUT_AUDIT_NOT_OPTIMIZATION_OBSERVATIONS",
        "protocol_sha256": sha256_file(args.plan),
        "designs": [],
    }
    for design in plan["benchmarks"]:
        row = rows[design["id"]]
        relative = Path(row["baseline_report"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Unsafe imported baseline path")
        receipt = validate_baseline(
            repo, design, args.baseline_root / relative, row["baseline_sha256"]
        )
        result["designs"].append({"design_id": design["id"], **receipt})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    print(json.dumps({"validated_designs": len(result["designs"]), "physical_claims": 0}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
