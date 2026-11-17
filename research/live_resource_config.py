"""Validate explicit, nonsecret live-run authorization and emit a bounded TOML.

This helper never writes or persists API keys. If the approved cap is below
the full-token allocation bound, it verifies a shared, non-resetting provider
key limit before any paid GitHub Actions step can be admitted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import urllib.request
from pathlib import Path

from research.benchmark_harness import build_schedule
from research.trial_executor import budget_manifest, cohort_authorization_blockers

SHA = re.compile(r"^[0-9a-f]{64}$")
BRANCH = re.compile(r"^physical/[A-Za-z0-9._/-]+$")


def verify_capped_openrouter_key(cap_usd: float) -> dict:
    """Confirm a single shared inference key has a lifetime cap <= approved USD.

    The response is checked, never copied into results or logs. The key itself
    must have a hard provider-side, non-resetting credit limit.
    """
    designer = os.getenv("RTLOPT_LLM_API_KEY") or os.getenv("OPENROUTER_API_KEY")
    learner = (
        os.getenv("RTLOPT_LEARNER_API_KEY")
        or os.getenv("RTLOPT_LLM_API_KEY")
        or os.getenv("OPENROUTER_API_KEY")
    )
    if not designer or not learner or designer != learner:
        raise ValueError("A single shared OpenRouter key is required for the cohort USD cap")
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/key",
        headers={"Authorization": "Bearer " + designer, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            metadata = json.load(response)["data"]
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError(
            "Could not independently verify the OpenRouter key spending limit"
        ) from None
    limit = metadata.get("limit")
    remaining = metadata.get("limit_remaining")
    if (
        type(limit) not in (int, float)
        or not math.isfinite(limit)
        or limit <= 0
        or limit > cap_usd
        or type(remaining) not in (int, float)
        or not math.isfinite(remaining)
        or remaining <= 0
        or metadata.get("limit_reset") is not None
    ):
        raise ValueError(
            "OpenRouter key must have a positive, non-resetting lifetime limit at or below the approved inference cap"
        )
    return {"key_limit_usd": float(limit), "key_remaining_usd": float(remaining)}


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
    key_limit_audit = None
    if budget["estimated_inference_upper_cost_usd"] > cap:
        if schedule["experiment_id"] != "dac-sonnet46-glm53-four-design-v2" or not require_keys:
            raise ValueError("Planned worst-case inference allocation exceeds approved cost cap")
        key_limit_audit = verify_capped_openrouter_key(cap)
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
            if key_limit_audit is not None:
                stream.write("provider_enforced_lifetime_inference_cap = true\n")
        stream.write(f"max_inference_usd = {cap!r}\n\n[execution]\n")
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
        "worst_case_estimated_inference_usd": budget["estimated_inference_upper_cost_usd"],
        "provider_enforced_lifetime_cap": key_limit_audit,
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
