"""Existing OSS-CAD gates for a candidate before running physical PPA."""
import argparse
import json
from dataclasses import replace
from pathlib import Path

from rtlbaseline.backends.base import sha256_file
from rtlbaseline.config import load_design
from rtlbaseline.stages.compile import compile_rtl
from rtlbaseline.stages.equivalence import check_equivalence
from rtlbaseline.stages.simulation import simulate_rtl
from rtlbaseline.stages.synthesis import synthesize_generic

GATES = ("compilation", "functional_simulation", "formal_equivalence", "generic_synthesis")


def verify_candidate(*, repo_root, candidate, output_dir, testbench_top, success_marker,
                     timeout=300):
    repo = Path(repo_root).resolve(strict=True)
    supplied = Path(candidate)
    if supplied.is_absolute() or ".." in supplied.parts or supplied.suffix != ".v":
        raise ValueError("Candidate must be a repository-relative .v file")
    file = (repo / supplied).resolve(strict=True)
    if not file.is_relative_to(repo) or not file.is_file():
        raise ValueError("Candidate must reside in repository")
    reference = load_design(
        repo / "benchmarks/open_source/rtllm/counter_12/design.toml"
    )
    if reference.top_module != "verified_counter_12" or len(reference.rtl_files) != 1:
        raise ValueError("Unexpected reference benchmark")
    candidate_config = replace(reference, rtl_files=(file,))
    destination = Path(output_dir).resolve()
    destination.mkdir(parents=True, exist_ok=False)
    raw = {
        "compilation": compile_rtl(
            candidate_config, log_dir=destination / "compilation", timeout=timeout
        )
    }
    if raw["compilation"]["status"] == "PASS":
        raw["functional_simulation"] = simulate_rtl(
            candidate_config, testbench_top=testbench_top,
            success_marker=success_marker, log_dir=destination / "simulation",
            timeout=timeout,
        )
    if raw.get("functional_simulation", {}).get("status") == "PASS":
        raw["formal_equivalence"] = check_equivalence(
            reference, candidate_files=[file], log_dir=destination / "formal",
            timeout=timeout,
        )
    if raw.get("formal_equivalence", {}).get("status") == "PASS":
        raw["generic_synthesis"] = synthesize_generic(
            candidate_config, log_dir=destination / "synthesis", timeout=timeout,
        )
    stages = {name: {"status": raw.get(name, {}).get("status", "NOT_RUN")} for name in GATES}
    verified = all(stage["status"] == "PASS" for stage in stages.values())
    record = {
        "schema_version": "1.0",
        "status": "PASS" if verified else "FAIL",
        "candidate_path": str(file.relative_to(repo)),
        "candidate_sha256": sha256_file(file),
        "golden_sha256": sha256_file(reference.rtl_files[0]),
        "testbench_top": testbench_top,
        "success_marker": success_marker,
        "stages": stages,
        "raw_stages": raw,
    }
    with (destination / "verification.json").open("x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--testbench-top", default="counter_12_tb")
    parser.add_argument("--success-marker", default="Your Design Passed")
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    result = verify_candidate(
        repo_root=args.repo, candidate=args.candidate, output_dir=args.output_dir,
        testbench_top=args.testbench_top, success_marker=args.success_marker,
        timeout=args.timeout,
    )
    print(json.dumps({"status": result["status"], "stages": result["stages"]}))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
