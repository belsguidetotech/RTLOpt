"""Validate explicit, nonsecret live-run authorization and emit a bounded TOML.

This helper never reads or writes API keys. It checks user-provided benchmark
baselines and role-specific prices before a manual GitHub Actions live dispatch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
from pathlib import Path

from research.benchmark_harness import build_schedule
from research.trial_executor import budget_manifest, cohort_authorization_blockers

SHA = re.compile(r"^[0-9a-f]{64}$")
BRANCH = re.compile(r"^physical/[A-Za-z0-9._/-]+$")


def _number(value, label: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{label} must be finite and nonnegative")
    return float(value)


def _quote(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("TOML string must be text")
    return json.dumps(value, ensure_ascii=True)


def prepare(
    repo: Path,
    plan: Path,
    payload: dict,
    output: Path,
    *,
    repo_name: str,
    require_keys: bool = True,
) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Authorization must be a JSON object")
    authorized = payload.get("authorization")
    if not isinstance(authorized, dict) or any(
        authorized.get(key) is not True
        for key in ("inference", "remote_physical", "candidate_publication")
    ):
        raise ValueError("Every live inference/remote/publication authorization must be true")
    cap = _number(authorized.get("max_inference_usd"), "max_inference_usd")
    info = payload.get("execution")
    if not isinstance(info, dict) or info.get("github_repo") != repo_name:
        raise ValueError("Live execution must target this exact GitHub repository")
    branch = info.get("physical_branch")
    if (
        not isinstance(branch, str)
        or not BRANCH.fullmatch(branch)
        or ".." in branch
        or branch.endswith("/")
    ):
        raise ValueError("Approved existing physical branch must be explicitly pinned")
    schedule = build_schedule(repo, plan)
    blockers = cohort_authorization_blockers(schedule, payload)
    if blockers:
        raise ValueError("; ".join(blockers))
    pricing = payload.get("pricing")
    if not isinstance(pricing, dict):
        raise ValueError("Provide independently verified Designer and Learner prices")
    keys = (
        "input_usd_per_million",
        "output_usd_per_million",
        "learner_input_usd_per_million",
        "learner_output_usd_per_million",
    )
    rates = {key: _number(pricing.get(key), key) for key in keys}
    budget = budget_manifest(schedule, rates)
    # Optional binding *maximum*, not an observed/average per-trial price.
    # A verbal estimate or prior invoice cannot satisfy this contract.
    fixed_price = authorized.get("contractual_all_inclusive_max_usd_per_trial")
    budget_mode = authorized.get("budget_mode")
    if budget_mode not in (None, "per_design_guard"):
        raise ValueError("Unknown D budget mode")
    if budget_mode == "per_design_guard":
        if fixed_price is not None:
            raise ValueError("Choose either fixed contractual price or guarded variable pricing")
        if _number(authorized.get("max_remote_physical_usd"), "max_remote_physical_usd") != 0:
            raise ValueError("Per-design guard requires no separately billed physical costs")
        if cap <= 0:
            raise ValueError("Per-design guard requires a positive inference allowance")
    if fixed_price is None:
        if budget_mode is None and budget["estimated_inference_upper_cost_usd"] > cap:
            raise ValueError("Planned worst-case inference allocation exceeds approved cost cap")
    else:
        fixed_price = _number(fixed_price, "contractual_all_inclusive_max_usd_per_trial")
        if authorized.get("contractual_price_verified") is not True:
            raise ValueError("Fixed trial price requires verified binding all-inclusive contract")
        total_cap = _number(authorized.get("max_total_usd"), "max_total_usd")
        physical_cap = _number(authorized.get("max_remote_physical_usd"), "max_remote_physical_usd")
        if cap + physical_cap > total_cap:
            raise ValueError("Separate inference and physical caps exceed total approved budget")
        if fixed_price * schedule["task_count"] > total_cap:
            raise ValueError(
                "Guaranteed full-cohort fixed-price maximum exceeds total approved budget"
            )
        # The service contract must cover inference, retries, and physical scoring;
        # otherwise the conservative admission calculation is still required.
        if authorized.get("contract_includes_inference_retries_and_physical") is not True:
            raise ValueError(
                "Fixed price must explicitly include retries and remote physical scoring"
            )
    benchmarks = payload.get("benchmarks")
    if not isinstance(benchmarks, dict):
        raise ValueError("Reviewed baseline paths and digests are required")
    files = {}
    for design in schedule["immutable_inputs"]["benchmarks"]:
        identity = design["id"]
        entry = benchmarks.get(identity)
        if not isinstance(entry, dict):
            raise ValueError(f"Missing approved baseline for {identity}")
        path = entry.get("baseline_report")
        sha = entry.get("baseline_sha256")
        if not isinstance(path, str) or not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError(f"Baseline path/hash not pinned for {identity}")
        resolved = (repo / path).resolve()
        if not resolved.is_relative_to(repo) or not resolved.is_file():
            raise ValueError(f"Reviewed baseline must exist inside checkout for {identity}")
        if hashlib.sha256(resolved.read_bytes()).hexdigest() != sha:
            raise ValueError(f"Reviewed baseline SHA mismatch for {identity}")
        if schedule["experiment_id"] == "dac-sonnet46-glm53-four-design-v2":
            from research.dac_baseline_validation import validate_baseline

            validate_baseline(repo, design, resolved, sha)
        files[identity] = {"baseline_report": path, "baseline_sha256": sha}
    if require_keys and not (os.getenv("RTLOPT_LLM_API_KEY") or os.getenv("OPENROUTER_API_KEY")):
        raise ValueError(
            "Designer API key required; the approved shared key may also serve the Learner"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        stream.write("[authorization]\n")
        for key in ("inference", "remote_physical", "candidate_publication"):
            stream.write(f"{key} = true\n")
        if schedule["experiment_id"] == "dac-sonnet46-glm53-four-design-v2":
            for key in ("experiment_id", "input_fingerprint_sha256"):
                stream.write(f"{key} = {_quote(authorized[key])}\n")
            for key in ("pricing_verified", "providers_verified", "github_secrets_verified"):
                stream.write(f"{key} = true\n")
            for key in ("max_paired_physical_runs", "max_remote_physical_usd"):
                stream.write(f"{key} = {authorized[key]!r}\n")
        stream.write(f"max_inference_usd = {cap!r}\n")
        if budget_mode == "per_design_guard":
            stream.write('budget_mode = "per_design_guard"\n')
        if fixed_price is not None:
            stream.write(f"max_total_usd = {total_cap!r}\n")
            stream.write(f"contractual_all_inclusive_max_usd_per_trial = {fixed_price!r}\n")
            stream.write("contractual_price_verified = true\n")
            stream.write("contract_includes_inference_retries_and_physical = true\n")
        stream.write("\n[execution]\n")
        stream.write(f"github_repo = {_quote(repo_name)}\n")
        stream.write(f"physical_branch = {_quote(branch)}\n\n[pricing]\n")
        for key in keys:
            stream.write(f"{key} = {rates[key]!r}\n")
        for identity, entry in files.items():
            stream.write(f"\n[benchmarks.{identity}]\n")
            stream.write(f"baseline_report = {_quote(entry['baseline_report'])}\n")
            stream.write(f"baseline_sha256 = {_quote(entry['baseline_sha256'])}\n")
    return {
        "kind": "AUTHORIZED_LIVE_RESOURCES_NO_SECRETS",
        "cohort": schedule["experiment_id"],
        "trials": schedule["task_count"],
        "approved_cost_cap_usd": cap,
        "per_design_cap_usd": cap / len(schedule["immutable_inputs"]["benchmarks"])
        if budget_mode == "per_design_guard"
        else None,
        "approved_total_cap_usd": total_cap if fixed_price is not None else None,
        "fixed_all_inclusive_max_per_trial_usd": fixed_price,
        "pricing_admission_basis": (
            "VERIFIED_BINDING_ALL_INCLUSIVE_PRICE"
            if fixed_price is not None
            else "CONSERVATIVE_TOKEN_ALLOCATION"
        ),
        "worst_case_estimated_inference_usd": budget["estimated_inference_upper_cost_usd"],
        "physical_branch": branch,
        "baseline_designs": sorted(files),
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--authorization-json", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--github-repo", required=True)
    p.add_argument(
        "--preflight-only",
        action="store_true",
        help="Allow missing keys for API-free readiness only",
    )
    args = p.parse_args()
    payload = json.loads(args.authorization_json.read_text())
    result = prepare(
        args.repo.resolve(),
        args.plan,
        payload,
        args.output,
        repo_name=args.github_repo,
        require_keys=not args.preflight_only,
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
