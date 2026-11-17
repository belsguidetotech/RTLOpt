"""Immutable-input, fail-closed research experiment plan for RTL optimization.

This planner does NOT generate RTL, execute agents, or evaluate an implementation.
It only hashes benchmark inputs and preregisters matched-budget trial schedules.
A separate runner must enforce the plan, respect feedback blinding, and attach
all tool evidence. No task in this module has an observed result.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import tomllib
from datetime import datetime, timezone
from itertools import product
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from rtlbaseline.config import load_design

SCHEMA = "1.0"
TRACKS = {"physical_optimization", "task_verification"}
SPLITS = {"pilot", "train", "dev", "test"}
ARMS = {"single_shot", "local_feedback", "physical_feedback", "reflector_curator"}
FEEDBACK_ACCESS = {
    "single_shot": "NONE",
    "local_feedback": "VERIFIED_PRE_LAYOUT_ONLY",
    "physical_feedback": "VERIFIED_POST_ROUTE",
    "reflector_curator": "EXPERIMENTAL_PREREGISTERED",
}
GIT_SHA = re.compile(r"^[0-9a-f]{40}$")
MODEL_ID = re.compile(r"^[A-Za-z0-9._/:+\-]+$")
SAFE_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
PROVIDER_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


class PlanError(ValueError):
    """An experiment cannot be scheduled without auditable frozen inputs."""


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _path(repo: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts or not relative.strip():
        raise PlanError(f"Unsafe repository-relative input: {relative}")
    path = repo / rel
    if path.is_symlink():
        raise PlanError(f"Symlink input not accepted: {relative}")
    resolved = path.resolve(strict=True)
    if not resolved.is_file() or not resolved.is_relative_to(repo):
        raise PlanError(f"Missing or external input file: {relative}")
    return resolved


def _names(value: Any, label: str, valid: set[str] | None = None) -> list[str]:
    if not isinstance(value, list) or not value:
        raise PlanError(f"{label} must be a nonempty array")
    if not all(isinstance(item, str) and SAFE_ID.fullmatch(item) for item in value):
        raise PlanError(f"{label} includes invalid identifiers")
    if len(value) != len(set(value)) or (valid is not None and not set(value) <= valid):
        raise PlanError(f"{label} includes duplicate or unknown values")
    return value


def _integer(value: Any, label: str, *, zero_ok: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < (0 if zero_ok else 1):
        raise PlanError(f"{label} must be {'non-negative' if zero_ok else 'positive'} integer")
    return value


def _model_names(value: Any) -> list[str]:
    if (
        not isinstance(value, list)
        or not value
        or any(not isinstance(model, str) or not MODEL_ID.fullmatch(model) for model in value)
        or len(value) != len(set(value))
    ):
        raise PlanError("models must be unique, exact model identifiers")
    return value


def _inference(config: Any) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise PlanError("[inference] configuration is required")
    backend = config.get("backend")
    provider = config.get("provider")
    endpoint = config.get("endpoint")
    if backend not in {"openrouter", "vllm", "direct_api"}:
        raise PlanError("Unrecognized inference backend")
    if not isinstance(provider, str) or not PROVIDER_ID.fullmatch(provider):
        raise PlanError("Specify exact inference provider (not automatic routing)")
    if not isinstance(endpoint, str):
        raise PlanError("Missing inference endpoint")
    parsed = urlsplit(endpoint)
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.scheme not in {"http", "https"}
        or (parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1"})
    ):
        raise PlanError("Inference endpoint must be an uncredentialed HTTPS URL or localhost")
    if backend == "openrouter" and endpoint.rstrip("/") != "https://openrouter.ai/api/v1":
        raise PlanError("OpenRouter endpoint must be its canonical API URL")
    temperature = config.get("temperature")
    if (
        isinstance(temperature, bool)
        or not isinstance(temperature, (int, float))
        or not math.isfinite(temperature)
        or not 0 <= temperature <= 2
    ):
        raise PlanError("Temperature must be numeric in [0,2]")
    if type(config.get("send_seed", True)) is not bool:
        raise PlanError("send_seed must be a boolean")
    return {
        "backend": backend,
        "provider": provider,
        "endpoint": endpoint,
        "temperature": float(temperature),
        "seed_is_requested_not_guaranteed": True,
        "model_revision_status": (
            "PROVIDER_OPAQUE"
            if backend in {"openrouter", "direct_api"}
            else "MUST_PIN_WEIGHTS_BEFORE_EXECUTION"
        ),
        "send_seed": config.get("send_seed", True),
        "api_timeout_seconds": _integer(
            config.get("api_timeout_seconds", 180), "api_timeout_seconds"
        ),
        "max_output_tokens": _integer(config.get("max_output_tokens"), "max_output_tokens"),
        "max_hypothesis_tokens": _integer(
            config.get("max_hypothesis_tokens"), "max_hypothesis_tokens"
        ),
    }


def _learner(config: Any) -> dict[str, Any]:
    """Optional separately pinned LLM Learner; absent for frozen legacy cohorts."""
    if not isinstance(config, dict):
        raise PlanError("[learner] must pin a model, provider and endpoint")
    model = _model_names([config.get("model")])[0]
    backend = config.get("backend")
    if backend != "openrouter":
        raise PlanError("Pilot Learner must use a pinned OpenRouter provider")
    provider = config.get("provider")
    if not isinstance(provider, str) or not PROVIDER_ID.fullmatch(provider):
        raise PlanError("Learner must pin a concrete OpenRouter provider")
    endpoint = config.get("endpoint")
    if endpoint != "https://openrouter.ai/api/v1":
        raise PlanError("Learner endpoint must be canonical OpenRouter API URL")
    send_seed = config.get("send_seed", True)
    if type(send_seed) is not bool:
        raise PlanError("Learner send_seed must be boolean")
    return {
        "model": model,
        "backend": backend,
        "provider": provider,
        "endpoint": endpoint,
        "max_output_tokens": _integer(config.get("max_output_tokens"), "learner max_output_tokens"),
        "api_timeout_seconds": _integer(
            config.get("api_timeout_seconds", 300), "learner api_timeout_seconds"
        ),
        "send_seed": send_seed,
        "strategy_only": True,
    }


def _record_design(repo: Path, item: dict[str, Any]) -> dict[str, Any]:
    identifier = item.get("id")
    track = item.get("track")
    split = item.get("split")
    dataset = item.get("dataset")
    if not isinstance(identifier, str) or not SAFE_ID.fullmatch(identifier):
        raise PlanError("Benchmark design requires a safe id")
    if not isinstance(dataset, str) or not SAFE_ID.fullmatch(dataset):
        raise PlanError(f"Benchmark {identifier}: invalid dataset")
    if track not in TRACKS or split not in SPLITS:
        raise PlanError(f"Benchmark {identifier}: unsupported track or split")
    source_revision = item.get("source_revision")
    if source_revision is not None and (
        not isinstance(source_revision, str) or not GIT_SHA.fullmatch(source_revision)
    ):
        raise PlanError(f"Benchmark {identifier}: source_revision must be full Git SHA")
    if dataset != "RTLLM" and source_revision is None:
        raise PlanError(f"Benchmark {identifier}: external dataset requires pinned source_revision")

    if track == "physical_optimization":
        manifest_rel = item.get("manifest")
        if not isinstance(manifest_rel, str):
            raise PlanError(f"Benchmark {identifier}: missing design manifest")
        path = _path(repo, manifest_rel)
        design = load_design(path)
        if design.design_id != identifier:
            raise PlanError(f"Benchmark {identifier}: manifest has design ID {design.design_id}")
        if not design.testbenches:
            raise PlanError(f"Benchmark {identifier}: cannot benchmark without testbench")
        sources = [*design.rtl_files, *design.testbenches]
        for optional in (design.specification, design.constraints, design.workload):
            if optional is not None:
                sources.append(optional)
        physical = item.get("physical_profile")
        if not isinstance(physical, str):
            raise PlanError(f"Benchmark {identifier}: missing physical profile")
        profile = _path(repo, physical)
        # Validate the reviewed per-design contracts, never infer readiness
        # from adapter_validated metadata alone. Runtime tool readiness is separate.
        adapted = False
        if (
            item.get("adapter_validated") is True
            and identifier == "counter_12"
            and profile.name == "openroad_orfs.toml"
        ):
            try:
                pins = tomllib.loads(profile.read_text(encoding="utf-8"))
                design_pin = pins["design"]
                orfs_commit = pins["source"]["commit"]
                image = pins["container"]["image"]
                pinned_golden = _path(repo, design_pin["rtl"])
                adapted = (
                    bool(GIT_SHA.fullmatch(orfs_commit))
                    and bool(re.fullmatch(r"openroad/orfs@sha256:[0-9a-f]{64}", image))
                    and design_pin["id"] == identifier
                    and design_pin["top_module"] == design.top_module
                    and pinned_golden in design.rtl_files
                    and _hash(pinned_golden.read_bytes()) == design_pin["rtl_sha256"]
                    and pins["physical"]["platform"] == "sky130hd"
                    and pins["physical"]["flow_variant"] == "base"
                )
            except (KeyError, TypeError, ValueError, tomllib.TOMLDecodeError):
                adapted = False
        if item.get("adapter_validated") is True and identifier in {
            "rtlopt_mac",
            "rtlopt_alu64",
            "rtlopt_fsm",
        }:
            from scripts.physical.verify_candidate import validate_design_contract

            try:
                validate_design_contract(repo, manifest_path=path, pins_file=profile)
                pins = tomllib.loads(profile.read_text(encoding="utf-8"))
                adapted = (
                    bool(GIT_SHA.fullmatch(pins["source"]["commit"]))
                    and bool(
                        re.fullmatch(
                            r"openroad/orfs@sha256:[0-9a-f]{64}", pins["container"]["image"]
                        )
                    )
                    and pins["physical"]["platform"] == "sky130hd"
                    and pins["physical"]["flow_variant"] == "base"
                )
            except (KeyError, TypeError, ValueError, OSError):
                adapted = False
        if adapted:
            # Freeze SDC and floorplan/config bytes, not only paths in the pins.
            pins = tomllib.loads(profile.read_text(encoding="utf-8"))
            for name in ("config", "constraints"):
                relative = pins["design"].get(name)
                if relative is not None:
                    sources.append(_path(repo, relative))
        readiness = "ELIGIBLE_FOR_SCHEDULING" if adapted else "BLOCKED_ADAPTER_NOT_VALIDATED"
        rtl_hashes = [_hash(src.read_bytes()) for src in design.rtl_files]
        return {
            "id": identifier,
            "dataset": dataset,
            "track": track,
            "split": split,
            "upstream_git_revision": source_revision,
            "manifest": manifest_rel,
            "manifest_sha256": _hash(path.read_bytes()),
            "source_file_sha256": {
                str(src.relative_to(repo)): _hash(src.read_bytes()) for src in sources
            },
            "rtl_fingerprint_sha256": _hash(_canonical(sorted(rtl_hashes))),
            "physical_profile": physical,
            "physical_profile_sha256": _hash(profile.read_bytes()),
            "readiness": readiness,
        }

    # CVDP tasks are evaluated with their native harness; they aren't PPA benchmarks.
    if item.get("adapter_validated") is True:
        raise PlanError("CVDP verification adapters must be evaluated separately")
    harness = item.get("harness")
    task_id = item.get("task_id")
    if not isinstance(harness, str) or not isinstance(task_id, str) or not task_id.strip():
        raise PlanError(f"Benchmark {identifier}: missing task/harness")
    manifest = _path(repo, harness)
    return {
        "id": identifier,
        "dataset": dataset,
        "track": track,
        "split": split,
        "upstream_git_revision": source_revision,
        "task_id": task_id,
        "harness": harness,
        "harness_sha256": _hash(manifest.read_bytes()),
        "readiness": "BLOCKED_TASK_HARNESS_ADAPTER",
    }


def build_schedule(repo_root: Path, plan_file: Path) -> dict[str, Any]:
    repo = repo_root.resolve(strict=True)
    plan = plan_file.resolve(strict=True)
    if not plan.is_file() or plan.is_symlink():
        raise PlanError("Missing or symlinked plan file")
    config = tomllib.loads(plan.read_text(encoding="utf-8"))
    info = config.get("experiment", {})
    if info.get("schema_version") != SCHEMA:
        raise PlanError("Unsupported experiment schema")
    exp_id = info.get("id")
    if not isinstance(exp_id, str) or not SAFE_ID.fullmatch(exp_id):
        raise PlanError("Experiment requires a safe id")
    arms = _names(info.get("arms"), "arms", ARMS)
    models = _model_names(info.get("models"))
    inference = _inference(config.get("inference"))
    learner = _learner(config["learner"]) if "learner" in config else None
    raw_seeds = info.get("seeds")
    if (
        not isinstance(raw_seeds, list)
        or not raw_seeds
        or len(set(map(str, raw_seeds))) != len(raw_seeds)
    ):
        raise PlanError("Specify unique nonempty inference seeds")
    seeds = [_integer(n, "seed") for n in raw_seeds]
    tries = _integer(info.get("max_attempts_per_trial"), "max_attempts_per_trial")
    ppa_budget = _integer(
        info.get("max_physical_runs_per_trial"), "max_physical_runs_per_trial", zero_ok=True
    )
    if ppa_budget > tries:
        raise PlanError("Physical run budget cannot exceed candidate attempt budget")
    model_calls = _integer(info.get("max_model_calls_per_trial"), "max_model_calls_per_trial")
    token_budget = _integer(info.get("max_total_tokens_per_trial"), "max_total_tokens_per_trial")
    eda_budget = _integer(info.get("max_eda_wall_seconds"), "max_eda_wall_seconds")
    designs = config.get("benchmarks")
    if not isinstance(designs, list) or not designs:
        raise PlanError("Define at least one benchmark")
    if any(not isinstance(d, dict) for d in designs):
        raise PlanError("Benchmark entries must be TOML tables")
    inventory = [_record_design(repo, d) for d in designs]
    ids = [d["id"] for d in inventory]
    if len(ids) != len(set(ids)):
        raise PlanError("Duplicate design ID across splits (data leakage risk)")
    if len({d["track"] for d in inventory}) != 1:
        raise PlanError("Keep physical optimization and task verification in separate plans")
    track = inventory[0]["track"]
    if track == "physical_optimization":
        if ppa_budget == 0:
            raise PlanError("Physical optimization needs post-route scoring for ALL arms")
    elif ppa_budget != 0 or "physical_feedback" in arms:
        raise PlanError("Task-verification benchmark cannot claim routed physical feedback")
    if "reflector_curator" in arms and info.get("reflector_curator_pre_registered") is not True:
        raise PlanError("Reflector/curator arm must be preregistered before evaluation")
    # Prevent identical golden RTL appearing in both development and held-out splits.
    for i, first in enumerate(inventory):
        for second in inventory[i + 1 :]:
            if (
                first["split"] != second["split"]
                and first.get("rtl_fingerprint_sha256") is not None
                and first["rtl_fingerprint_sha256"] == second.get("rtl_fingerprint_sha256")
            ):
                raise PlanError("Identical RTL appears in different benchmark splits")
    freeze_inputs = {
        "experiment": exp_id,
        "track": track,
        "arms": arms,
        "models": models,
        "inference": inference,
        **({"learner": learner} if learner is not None else {}),
        "seeds": seeds,
        "attempts": tries,
        "physical_budget_for_scoring_each_arm": ppa_budget,
        "model_call_budget": model_calls,
        "token_budget": token_budget,
        "eda_wall_seconds_budget": eda_budget,
        "benchmarks": inventory,
        "feedback_access": {arm: FEEDBACK_ACCESS[arm] for arm in arms},
        "physical_measurements_hidden_during_generation_except": (
            "physical_feedback" if track == "physical_optimization" else None
        ),
    }
    plan_hash = _hash(_canonical(freeze_inputs))
    tasks = []
    for design, arm, model, seed in product(inventory, arms, models, seeds):
        trial_id = _hash(_canonical([plan_hash, design["id"], arm, model, seed]))[:20]
        tasks.append(
            {
                "trial_id": trial_id,
                "design_id": design["id"],
                "dataset": design["dataset"],
                "split": design["split"],
                "track": track,
                "arm": arm,
                "model": model,
                **(
                    {"learner_model": learner["model"], "learner_provider": learner["provider"]}
                    if learner is not None
                    else {}
                ),
                "seed_requested": seed,
                "max_attempts": tries,
                # Measurement budgets are identical across all arms. The no-feedback
                # arm's measurements are blinded until candidate generation ends.
                "max_physical_runs_for_scoring": ppa_budget,
                "physical_feedback_visible_to_designer": (
                    arm == "physical_feedback" and track == "physical_optimization"
                ),
                "max_model_calls": model_calls,
                "max_total_tokens": token_budget,
                "max_eda_wall_seconds": eda_budget,
                "feedback_access": FEEDBACK_ACCESS[arm],
                "readiness": design["readiness"],
                "status": "PLANNED_NOT_EXECUTED",
                "evaluation": None,
                "physical_result": None,
            }
        )
    return {
        "schema_version": SCHEMA,
        "kind": "RTLOPT_RESEARCH_SCHEDULE",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "experiment_id": exp_id,
        "plan_sha256": _hash(plan.read_bytes()),
        "input_fingerprint_sha256": plan_hash,
        "immutable_inputs": freeze_inputs,
        "task_count": len(tasks),
        "ready_trial_count": sum(t["readiness"] == "ELIGIBLE_FOR_SCHEDULING" for t in tasks),
        "tasks": tasks,
        "limitations": [
            "PLANNING ONLY: no model inference, proofs, physical PPA, or outcomes",
            "Execution needs an adapter that enforces budgets and feedback blinding",
            "Provider and remote model IDs do not guarantee immutable model weights",
            "Seed requests may be ignored by hosted providers; record actual response details",
            "The same physical measurement budget is allocated to each arm for fair scoring",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = build_schedule(args.repo, args.plan)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(result, out, indent=2, sort_keys=True, allow_nan=False)
            out.write("\n")
    except (PlanError, FileNotFoundError, OSError, ValueError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "status": "PLANNED_ONLY",
                "tasks": result["task_count"],
                "ready_trials": result["ready_trial_count"],
                "input_sha256": result["input_fingerprint_sha256"],
                "output": str(args.output),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
