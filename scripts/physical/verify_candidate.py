"""Run existing OSS CAD Suite gates before allowing costly physical PPA."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from rtlbaseline.backends.base import sha256_file
from rtlbaseline.backends.orfs_pair import GATES, _relative_candidate, _root_file
from rtlbaseline.config import load_design
from rtlbaseline.stages.compile import compile_rtl
from rtlbaseline.stages.equivalence import check_equivalence
from rtlbaseline.stages.simulation import simulate_rtl
from rtlbaseline.stages.synthesis import synthesize_generic


def verify_candidate(
    *,
    repo_root: str | Path,
    candidate: str | Path,
    output_dir: str | Path,
    testbench_top: str,
    success_marker: str,
    timeout: float = 300,
) -> dict:
    """Fail closed on missing tools, failed simulation, or unproved equivalence."""
    repo = Path(repo_root).resolve(strict=True)
    selected, candidate_rel = _relative_candidate(repo, candidate)
    manifest = _root_file(repo, "benchmarks/open_source/rtllm/counter_12/design.toml")
    reference = load_design(manifest)
    if reference.top_module != "verified_counter_12" or len(reference.rtl_files) != 1:
        raise ValueError("Unexpected reference design")
    candidate_config = replace(reference, rtl_files=(selected,))
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=False)
    raw = {}
    raw["compilation"] = compile_rtl(
        candidate_config, log_dir=output / "compilation", timeout=timeout
    )
    if raw["compilation"]["status"] == "PASS":
        raw["functional_simulation"] = simulate_rtl(
            candidate_config,
            testbench_top=testbench_top,
            success_marker=success_marker,
            log_dir=output / "simulation",
            timeout=timeout,
        )
    if raw.get("functional_simulation", {}).get("status") == "PASS":
        raw["formal_equivalence"] = check_equivalence(
            reference,
            candidate_files=(selected,),
            log_dir=output / "formal",
            timeout=timeout,
        )
    if raw.get("formal_equivalence", {}).get("status") == "PASS":
        raw["generic_synthesis"] = synthesize_generic(
            candidate_config,
            log_dir=output / "synthesis",
            timeout=timeout,
        )
    stages = {gate: {"status": raw.get(gate, {}).get("status", "NOT_RUN")} for gate in GATES}
    status = "PASS" if all(stage["status"] == "PASS" for stage in stages.values()) else "FAIL"
    record = {
        "schema_version": "1.0",
        "status": status,
        "candidate_path": candidate_rel,
        "candidate_sha256": sha256_file(selected),
        "golden_sha256": sha256_file(reference.rtl_files[0]),
        "testbench_top": testbench_top,
        "success_marker": success_marker,
        "stages": stages,
        "raw_stages": raw,
    }
    (output / "verification.json").write_text(
        json.dumps(record, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="OSS CAD correctness gates before OpenROAD")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--testbench-top", default="counter_12_tb")
    parser.add_argument("--success-marker", default="Your Design Passed")
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    result = verify_candidate(
        repo_root=args.repo,
        candidate=args.candidate,
        output_dir=args.output_dir,
        testbench_top=args.testbench_top,
        success_marker=args.success_marker,
        timeout=args.timeout,
    )
    print(json.dumps({"status": result["status"], "stages": result["stages"]}))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
