"""Preregistered, bounded trial execution with persistent, fail-closed resume.

Dry-run freezes plans and inventories blockers; it never calls inference or EDA.
Execute requires an explicit resource authorization file. An interrupted stage
without an authoritative receipt is ambiguous and cannot be blindly replayed.
All results from test backends must remain labeled synthetic.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import math
import os
import shutil
import subprocess
import tempfile
import tomllib
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable

from research.benchmark_harness import _canonical, _hash, build_schedule

SCHEMA = "1.0"
MODES = {"single_shot": "none", "local_feedback": "local", "physical_feedback": "physical"}
BENCHES = {
    "counter_12": ("counter_12_tb", "Your Design Passed"),
    "rtlopt_mac": ("rtlopt_mac_tb", "RTLRECIPE_MAC_PASS"),
    "rtlopt_alu64": ("rtlopt_alu64_tb", "RTLRECIPE_ALU64_PASS"),
    "rtlopt_fsm": ("rtlopt_fsm_tb", "RTLRECIPE_FSM_PASS"),
}


class ExecutionError(ValueError):
    """Evidence, plan, permissions or budgets prevent further execution."""


class AmbiguousStage(ExecutionError):
    """A side effect may have happened; reconcile evidence before continuing."""


def digest(path: Path) -> str:
    return _hash(path.read_bytes())


def read(path: Path) -> dict[str, Any]:
    if path.is_symlink():
        raise ExecutionError(f"Symlink evidence refused: {path}")
    obj = json.loads(path.read_text())
    if not isinstance(obj, dict):
        raise ExecutionError("Expected evidence object")
    return obj


def write_new(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def projection(path: Path, obj: Any) -> None:
    """Replace a derived view, never the append-only scientific ledger."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ExecutionError("Projection symlink refused")
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        stream.write(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
        temporary = Path(stream.name)
    temporary.replace(path)


def source_snapshot(repo: Path) -> dict[str, Any]:
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()
    sources = {}
    for directory in ("agents", "rtlbaseline", "research", "scripts", "tests"):
        for path in sorted((repo / directory).rglob("*.py")):
            sources[str(path.relative_to(repo))] = digest(path)
    # Tcl and shell adapters, SDC and ORFS make settings affect the experiment
    # as directly as Python does. Candidate/results trees remain excluded.
    for directory, suffixes in (
        ("scripts", {".sh", ".tcl"}),
        ("physical/openroad", {".mk", ".sdc", ".tcl"}),
    ):
        for path in sorted((repo / directory).rglob("*")):
            if path.is_file() and path.suffix in suffixes:
                sources[str(path.relative_to(repo))] = digest(path)
    for path in sorted((repo / ".github/workflows").glob("*.yml")):
        sources[str(path.relative_to(repo))] = digest(path)
    for directory in ("configs", "research/protocols", "agents/prompts"):
        for path in sorted((repo / directory).rglob("*")):
            if path.is_file() and path.suffix in {".yaml", ".toml", ".md"}:
                sources[str(path.relative_to(repo))] = digest(path)
    sources["agents/config.yaml"] = digest(repo / "agents/config.yaml")
    sources["pyproject.toml"] = digest(repo / "pyproject.toml")
    sources["uv.lock"] = digest(repo / "uv.lock")
    return {"commit": head, "files_sha256": sources, "tree_sha256": _hash(_canonical(sources))}


def freeze(repo: Path, plan: Path, output: Path, *, resume: bool) -> dict[str, Any]:
    schedule = build_schedule(repo, plan)
    folder = output / "manifests"
    frozen = folder / "pilot_schedule.json"
    source = source_snapshot(repo)
    if frozen.exists():
        if not resume:
            raise ExecutionError("Existing plan: use --resume; never overwrite preregistration")
        receipt = read(folder / "preregistration.json")
        if digest(frozen) != receipt["schedule_sha256"]:
            raise ExecutionError("Frozen schedule was tampered")
        existing = read(frozen)
        if existing["input_fingerprint_sha256"] != schedule["input_fingerprint_sha256"]:
            raise ExecutionError("Frozen input hashes or budgets changed")
        if existing["tasks"] != schedule["tasks"]:
            raise ExecutionError("Frozen trial identities changed")
        if (
            digest(plan) != receipt["plan_sha256"]
            or source["tree_sha256"] != receipt["source"]["tree_sha256"]
        ):
            raise ExecutionError("Plan or implementation changed after preregistration")
        return existing
    folder.mkdir(parents=True, exist_ok=True)
    write_new(frozen, schedule)
    (folder / "plan.toml").write_bytes(plan.read_bytes())
    write_new(
        folder / "preregistration.json",
        {
            "schema_version": SCHEMA,
            "schedule_sha256": digest(frozen),
            "plan_sha256": digest(plan),
            "source": source,
            "python": __import__("sys").version,
            "packages": {
                name: importlib.metadata.version(name)
                for name in ("requests", "pydantic", "pytest")
            },
        },
    )
    return schedule


def budget_manifest(schedule: dict[str, Any], pricing: dict | None = None) -> dict[str, Any]:
    tasks = schedule["tasks"]
    inf = schedule["immutable_inputs"]["inference"]
    calls = sum(t["max_model_calls"] for t in tasks)
    tokens = sum(t["max_total_tokens"] for t in tasks)
    physical = sum(t["max_physical_runs_for_scoring"] for t in tasks)
    output = sum(t["max_attempts"] for t in tasks) * (
        inf["max_hypothesis_tokens"] + 2 * inf["max_output_tokens"]
    )
    estimated = None
    if pricing is not None:
        rates = [pricing.get("input_usd_per_million"), pricing.get("output_usd_per_million")]
        if schedule["immutable_inputs"].get("learner") is not None:
            rates.extend(
                [
                    pricing.get("learner_input_usd_per_million"),
                    pricing.get("learner_output_usd_per_million"),
                ]
            )
        if not all(type(r) in (int, float) and math.isfinite(r) and r >= 0 for r in rates):
            raise ExecutionError("Explicit nonnegative pricing required")
        # One shared budget admits both role models: charge every allocated token
        # at the highest verified role rate as a safe upper bound.
        estimated = tokens * max(rates) / 1_000_000
    return {
        "schema_version": SCHEMA,
        "kind": "PLANNED_MAXIMA_NOT_MEASUREMENTS",
        "trials": len(tasks),
        "candidate_attempts": sum(t["max_attempts"] for t in tasks),
        "max_model_calls": calls,
        "max_total_allocated_tokens": tokens,
        "max_output_token_allocation": output,
        "max_paired_physical_runs": physical,
        "max_physical_implementations": physical * 2,
        "max_eda_wall_seconds": sum(t["max_eda_wall_seconds"] for t in tasks),
        "estimated_inference_upper_cost_usd": estimated,
        "physical_cost_usd": None,
        "total_measured_cost_usd": None,
        "pricing_status": "OPERATOR_SUPPLIED_ESTIMATE" if pricing else "UNAVAILABLE_NOT_ZERO",
        "seed_determinism": "REQUESTED_NOT_GUARANTEED",
    }


def cohort_authorization_blockers(schedule: dict, resources: dict) -> list[str]:
    """Experiment A's approval must never admit the independent D cohort."""
    if schedule["experiment_id"] != "dac-sonnet46-glm53-four-design-v2":
        return []
    approval = resources.get("authorization", {})
    blockers = []
    for field, expected in (
        ("experiment_id", schedule["experiment_id"]),
        ("input_fingerprint_sha256", schedule["input_fingerprint_sha256"]),
        ("pricing_verified", True),
        ("providers_verified", True),
        ("github_secrets_verified", True),
    ):
        if approval.get(field) != expected or (
            expected is True and approval.get(field) is not True
        ):
            blockers.append(f"D_AUTHORIZATION_REQUIRED:{field}")
    paired = approval.get("max_paired_physical_runs")
    needed = sum(task["max_physical_runs_for_scoring"] for task in schedule["tasks"])
    if type(paired) is not int or paired < needed:
        blockers.append("D_AUTHORIZATION_REQUIRED:max_paired_physical_runs")
    cap = approval.get("max_remote_physical_usd")
    if type(cap) not in (int, float) or not math.isfinite(cap) or cap < 0:
        blockers.append("D_AUTHORIZATION_REQUIRED:max_remote_physical_usd")
    return blockers


def readiness(repo: Path, schedule: dict[str, Any], resources: dict) -> dict[str, Any]:
    """Inspect files and tool presence only; no credential reads or tool execution."""
    from agents.context import load_design_context
    from scripts.physical.verify_candidate import validate_design_contract

    tools = {
        name: shutil.which(name) for name in ("iverilog", "vvp", "yosys", "eqy", "gh", "openroad")
    }
    designs = []
    for design in schedule["immutable_inputs"]["benchmarks"]:
        blockers = cohort_authorization_blockers(schedule, resources)
        contract = None
        try:
            contract = validate_design_contract(
                repo, manifest_path=design["manifest"], pins_file=design["physical_profile"]
            )
        except (OSError, ValueError, KeyError) as exc:
            blockers.append(f"PHYSICAL_CONTRACT:{type(exc).__name__}")
        setting = resources.get("benchmarks", {}).get(design["id"], {})
        baseline = setting.get("baseline_report")
        baseline_hash = setting.get("baseline_sha256")
        if baseline is None:
            blockers.append("MISSING_AUTHORIZED_FROZEN_BASELINE")
        else:
            path = Path(baseline)
            if not path.is_absolute():
                path = repo / path
            try:
                if digest(path) != baseline_hash:
                    raise ExecutionError("Baseline hash not authorized")
                load_design_context(repo / design["manifest"], path)
                if schedule["experiment_id"] == "dac-sonnet46-glm53-four-design-v2":
                    from research.dac_baseline_validation import validate_baseline

                    validate_baseline(repo, design, path, baseline_hash)
                else:
                    from research.experiment_a_preflight import validate_baseline_inputs

                    validate_baseline_inputs(repo, repo / design["manifest"], path)
            except (OSError, ValueError, TypeError):
                blockers.append("INVALID_OR_CHANGED_BASELINE")
        for tool in ("iverilog", "vvp", "yosys", "eqy", "gh"):
            if tools[tool] is None:
                blockers.append(f"UNAVAILABLE_TOOL:{tool}")
        for permission in ("inference", "remote_physical", "candidate_publication"):
            if resources.get("authorization", {}).get(permission) is not True:
                blockers.append(f"NOT_AUTHORIZED:{permission}")
        if not (os.getenv("RTLOPT_LLM_API_KEY") or os.getenv("OPENROUTER_API_KEY")):
            blockers.append("MISSING_DESIGNER_API_KEY")
        if schedule["immutable_inputs"].get("learner") and not (
            os.getenv("RTLOPT_LEARNER_API_KEY")
            or os.getenv("RTLOPT_LLM_API_KEY")
            or os.getenv("OPENROUTER_API_KEY")
        ):
            blockers.append("MISSING_LEARNER_API_KEY")
        if not resources.get("execution", {}).get("physical_branch"):
            blockers.append("MISSING_REMOTE_PHYSICAL_BRANCH")
        if not resources.get("execution", {}).get("github_repo"):
            blockers.append("MISSING_GITHUB_REPOSITORY")
        if not isinstance(
            resources.get("authorization", {}).get("max_inference_usd"), (int, float)
        ):
            blockers.append("MISSING_APPROVED_INFERENCE_COST_CAP")
        if resources.get("pricing") is None:
            blockers.append("MISSING_VERIFIED_PRICING_FOR_COST_ADMISSION")
        else:
            budget = budget_manifest(schedule, resources["pricing"])
            cap = resources.get("authorization", {}).get("max_inference_usd")
            approval = resources.get("authorization", {})
            fixed = approval.get("contractual_all_inclusive_max_usd_per_trial")
            is_contract = (
                schedule["experiment_id"] == "dac-sonnet46-glm53-four-design-v2"
                and type(fixed) in (int, float)
                and math.isfinite(fixed)
                and fixed >= 0
                and approval.get("contractual_price_verified") is True
                and approval.get("contract_includes_inference_retries_and_physical") is True
                and type(approval.get("max_total_usd")) in (int, float)
                and math.isfinite(approval["max_total_usd"])
                and fixed * len(schedule["tasks"]) <= approval["max_total_usd"]
                and type(cap) in (int, float)
                and math.isfinite(cap)
                and type(approval.get("max_remote_physical_usd")) in (int, float)
                and cap + approval["max_remote_physical_usd"] <= approval["max_total_usd"]
            )
            guard_mode = (
                approval.get("budget_mode") == "per_design_guard"
                and schedule["experiment_id"] == "dac-sonnet46-glm53-four-design-v2"
                and type(cap) in (float, int)
                and math.isfinite(cap)
                and cap > 0
                and approval.get("max_remote_physical_usd") == 0
            )
            if (
                not is_contract
                and not guard_mode
                and (
                    type(cap) not in (int, float)
                    or not math.isfinite(cap)
                    or cap < budget["estimated_inference_upper_cost_usd"]
                )
            ):
                blockers.append("COST_ESTIMATE_EXCEEDS_APPROVED_CAP")
        if schedule["immutable_inputs"]["inference"]["backend"] == "vllm":
            blockers.append("SERVED_VLLM_WEIGHTS_ATTESTATION_NOT_IMPLEMENTED")
        designs.append(
            {
                "design_id": design["id"],
                "contract": contract,
                "blockers": blockers,
                "status": "READY" if not blockers else "BLOCKED",
            }
        )
    return {
        "schema_version": SCHEMA,
        "kind": "OFFLINE_READINESS_ONLY",
        "tools": tools,
        "designs": designs,
    }


class TrialStore:
    """Hash-chained append-only events and verifiable per-stage receipts."""

    def __init__(self, root: Path, task: dict, fingerprint: str):
        self.root, self.task, self.fingerprint = root, task, fingerprint
        self.path = root / "raw/executor" / task["trial_id"] / "events.jsonl"
        self.events: list[dict] = []
        self.spend_guard = None
        self._reload()

    def _reload(self) -> None:
        """Read again after taking the lock; another worker may have finished."""
        self.events = []
        fingerprint, task = self.fingerprint, self.task
        if self.path.is_symlink():
            raise ExecutionError("Trial ledger symlink refused")
        if self.path.exists():
            previous = None
            for line in self.path.read_text().splitlines():
                item = json.loads(line)
                sha = item.pop("sha256")
                if (
                    sha != _hash(_canonical(item))
                    or item["previous_sha256"] != previous
                    or item["plan_fingerprint"] != fingerprint
                    or item["trial_id"] != task["trial_id"]
                    or item["seq"] != len(self.events) + 1
                ):
                    raise ExecutionError("Trial ledger integrity failure")
                item["sha256"] = sha
                self.events.append(item)
                previous = sha

    @contextmanager
    def exclusive(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = self.path.parent / "execution.lock"
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise ExecutionError("Trial is locked; reconcile a stale lock explicitly") from exc
        try:
            os.write(fd, f"pid={os.getpid()}\n".encode())
            os.close(fd)
            self._reload()
            yield
        finally:
            lock.unlink(missing_ok=True)

    def append(self, event: str, **payload: Any) -> dict:
        item = {
            "seq": len(self.events) + 1,
            "event": event,
            "payload": payload,
            "plan_fingerprint": self.fingerprint,
            "trial_id": self.task["trial_id"],
            "previous_sha256": self.events[-1]["sha256"] if self.events else None,
        }
        item["sha256"] = _hash(_canonical(item))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(item, sort_keys=True, allow_nan=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        self.events.append(item)
        return item

    def refs(self, paths: list[Path]) -> list[dict]:
        return [{"path": str(p.resolve()), "sha256": digest(p)} for p in paths]

    def verify(self) -> None:
        for event in self.events:
            for ref in event["payload"].get("artifacts", []):
                path = Path(ref["path"])
                if path.is_symlink() or not path.is_file() or digest(path) != ref["sha256"]:
                    raise ExecutionError("Missing or tampered trial evidence")

    def receipt(self, key: str) -> dict | None:
        self.verify()
        matches = [
            e["payload"] for e in self.events if e["event"] == "DONE" and e["payload"]["key"] == key
        ]
        if len(matches) > 1:
            raise ExecutionError("Duplicate stage receipt")
        return matches[0]["result"] if matches else None

    def stage(
        self,
        key: str,
        operation: Callable[[], tuple[dict, list[Path]]],
        reconcile: Callable[[], tuple[dict, list[Path]] | None] | None = None,
    ) -> dict:
        existing = self.receipt(key)
        if existing is not None:
            return existing
        pending = any(e["event"] == "INTENT" and e["payload"]["key"] == key for e in self.events)
        if pending:
            recovered = reconcile() if reconcile else None
            if recovered is None:
                raise AmbiguousStage(f"Stage {key} interrupted; refuse duplicate side effect")
            result, paths = recovered
        else:
            self.append("INTENT", key=key)
            result, paths = operation()
        self.append("DONE", key=key, result=result, artifacts=self.refs(paths))
        return result

    def reserve_call(
        self,
        *,
        prompt_bytes: int,
        max_tokens: int,
        role: str = "designer",
        model: str | None = None,
        require_openrouter_cost_basis: bool = False,
    ) -> int:
        if (
            type(prompt_bytes) is not int
            or prompt_bytes < 0
            or type(max_tokens) is not int
            or max_tokens <= 0
        ):
            raise ExecutionError(
                "Call allocation must use nonnegative prompt bytes and positive output tokens"
            )
        calls = [e for e in self.events if e["event"] == "MODEL_CALL_RESERVED"]
        allocated = sum(e["payload"]["allocated_tokens"] for e in calls)
        # Conservative admission allocation; actual provider usage is independently audited.
        reservation = prompt_bytes + 1024 + max_tokens
        if (
            len(calls) >= self.task["max_model_calls"]
            or allocated + reservation > self.task["max_total_tokens"]
        ):
            raise ExecutionError("Model-call/token allocation budget exhausted")
        if role not in {"designer", "learner"}:
            raise ExecutionError("Unknown inference role")
        reserved_cost = None
        if self.spend_guard is not None:
            from research.design_spend_guard import SpendLimitError

            reserved_cost = self.spend_guard.reservation(role, prompt_bytes, max_tokens)
            try:
                self.spend_guard.check(reserved_cost)
            except SpendLimitError as exc:
                raise ExecutionError(str(exc)) from exc
        number = len(calls) + 1
        self.append(
            "MODEL_CALL_RESERVED",
            number=number,
            role=role,
            model=model,
            allocated_tokens=reservation,
            max_output_tokens=max_tokens,
            **({"reserved_cost_usd": reserved_cost} if reserved_cost is not None else {}),
            **({"require_openrouter_cost_basis": True} if require_openrouter_cost_basis else {}),
        )
        return number


class MeteredChat:
    """Reserve before dispatch, preserve unknown usage on failed/opaque calls."""

    def __init__(
        self,
        client: Any,
        store: TrialStore,
        *,
        role: str = "designer",
        model: str | None = None,
    ):
        self.client, self.store = client, store
        self.role, self.model = role, model

    def generate(self, *, system_prompt: str, user_prompt: str, max_tokens: int):
        from agents.inference.client import InferenceError

        try:
            number = self.store.reserve_call(
                prompt_bytes=len((system_prompt + user_prompt).encode()),
                max_tokens=max_tokens,
                role=self.role,
                model=self.model,
                require_openrouter_cost_basis=getattr(
                    getattr(self.client, "settings", None), "capture_openrouter_cost", False
                ),
            )
        except ExecutionError as exc:
            raise InferenceError(str(exc), code="TRIAL_BUDGET_EXHAUSTED") from exc
        try:
            text, finish, evidence = self.client.generate(
                system_prompt=system_prompt, user_prompt=user_prompt, max_tokens=max_tokens
            )
        except InferenceError as exc:
            evidence = exc.event or {"outcome": "ERROR_USAGE_UNKNOWN", "usage": {}}
            self._record(number, evidence)
            raise
        self._record(number, evidence)
        return text, finish, evidence

    def _record(self, number: int, evidence: dict) -> None:
        path = self.store.path.parent / "calls" / f"call-{number:03d}.json"
        write_new(path, evidence)
        self.store.append(
            "MODEL_CALL_FINISHED",
            number=number,
            role=self.role,
            model=self.model,
            usage=evidence.get("usage", {}),
            cost_usd=evidence.get("cost_usd"),
            cost_basis=evidence.get("cost_basis"),
            artifacts=self.store.refs([path]),
        )


def usage(store: TrialStore) -> dict:
    reserved = [e for e in store.events if e["event"] == "MODEL_CALL_RESERVED"]
    finished = [e for e in store.events if e["event"] == "MODEL_CALL_FINISHED"]
    for event in finished:
        for ref in event["payload"].get("artifacts", []):
            path = Path(ref["path"])
            if path.is_symlink() or not path.is_file() or digest(path) != ref["sha256"]:
                raise ExecutionError("Missing or tampered inference receipt")
    valid = len(reserved) == len(finished) and all(
        all(
            type(e["payload"]["usage"].get(k)) is int and e["payload"]["usage"][k] >= 0
            for k in ("prompt_tokens", "completion_tokens")
        )
        for e in finished
    )
    actual = (
        sum(
            sum(e["payload"]["usage"][k] for k in ("prompt_tokens", "completion_tokens"))
            for e in finished
        )
        if valid
        else None
    )
    per_role: dict[str, dict[str, Any]] = {}
    # Older persisted ledgers and synthetic fixtures have no numbered receipts.
    # Pair those with reserved calls in order; never invent a model outcome.
    finished_by_number: dict[int, dict] = {}
    for position, event in enumerate(finished, 1):
        number = event["payload"].get("number", position)
        if type(number) is not int or number in finished_by_number:
            raise ExecutionError("Duplicate or invalid model-call receipt number")
        finished_by_number[number] = event
    reserved_numbers = [event["payload"].get("number", n) for n, event in enumerate(reserved, 1)]
    if (
        any(type(n) is not int or n <= 0 for n in reserved_numbers)
        or len(set(reserved_numbers)) != len(reserved_numbers)
        or not set(finished_by_number).issubset(reserved_numbers)
    ):
        raise ExecutionError("Model-call receipt does not match a unique reservation")
    for position, event in enumerate(reserved, 1):
        payload = event["payload"]
        role = payload.get("role", "designer")
        target = per_role.setdefault(role, {"model": payload.get("model"), "calls": 0, "tokens": 0})
        if target["model"] is not None and payload.get("model") != target["model"]:
            raise ExecutionError("Model changed within the same inference role")
        target["calls"] += 1
        receipt = finished_by_number.get(payload.get("number", position))
        if receipt is not None and receipt["payload"].get("role", role) != role:
            raise ExecutionError("Model role differs between reservation and receipt")
        if receipt is not None and receipt["payload"].get(
            "model", payload.get("model")
        ) != payload.get("model"):
            raise ExecutionError("Model differs between reservation and receipt")
        if receipt is None or any(
            type(receipt["payload"].get("usage", {}).get(key)) is not int
            or receipt["payload"]["usage"][key] < 0
            for key in ("prompt_tokens", "completion_tokens")
        ):
            target["tokens"] = None
        elif target["tokens"] is not None:
            target["tokens"] += (
                receipt["payload"]["usage"]["prompt_tokens"]
                + receipt["payload"]["usage"]["completion_tokens"]
            )
    store_root = getattr(store, "root", None)
    schedule_path = store_root / "manifests/pilot_schedule.json" if store_root else None
    strict_cost_basis = (
        store.task.get("experiment_id") == "dac-sonnet46-glm53-four-design-v2"
        or any(e["payload"].get("require_openrouter_cost_basis") is True for e in reserved)
        or (
            schedule_path is not None
            and schedule_path.is_file()
            and read(schedule_path).get("experiment_id") == "dac-sonnet46-glm53-four-design-v2"
        )
    )
    costs = [event["payload"].get("cost_usd") for event in finished]
    cost_audited = len(reserved) == len(finished) and all(
        type(cost) in (int, float)
        and math.isfinite(cost)
        and cost >= 0
        and (
            not strict_cost_basis
            or event["payload"].get("cost_basis") == "PROVIDER_REPORTED_USAGE_COST_USD"
        )
        for cost, event in zip(costs, finished, strict=True)
    )
    if strict_cost_basis and not reserved:
        cost_audited = False
    measured_cost = sum(costs) if cost_audited else None
    return {
        "measured_cost_usd": measured_cost,
        "cost_basis": ("PROVIDER_REPORTED_USAGE_COST_USD" if cost_audited else None)
        if strict_cost_basis
        else ("PROVIDER_REPORTED" if cost_audited else "UNAVAILABLE_NOT_ZERO"),
        "role_usage": per_role,
        "model_calls": len(reserved),
        "allocated_tokens": sum(e["payload"]["allocated_tokens"] for e in reserved),
        "total_tokens": actual,
        "model_usage_audited": valid,
        "budget_audited": valid and actual is not None and actual <= store.task["max_total_tokens"],
    }


def blocked_trial(task: dict, blockers: list[str]) -> dict:
    return {
        "schema_version": SCHEMA,
        "kind": "RTLOPT_EXECUTED_TRIAL",
        **task,
        "evidence_origin": "NEW_PREREGISTERED_TRIAL",
        "status": "BLOCKED_NOT_EXECUTED",
        "attempts": [],
        "model_calls": 0,
        "allocated_tokens": 0,
        "total_tokens": None,
        "physical_scoring_runs": 0,
        "measured_cost_usd": None,
        "any_verified_ppa_improvement": None,
        "confirmatory_eligible": False,
        "budget_audited": False,
        "feedback_lineage_audited": False,
        "blockers": blockers,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--resources", type=Path, help="Approved resource TOML; never store credentials"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--select-design",
        choices=sorted(BENCHES),
        help="For the frozen 36-trial schedule, execute one design per GitHub job",
    )
    parser.add_argument(
        "--select-trial",
        help="Execute exactly one trial from the original frozen schedule (20-character ID)",
    )
    args = parser.parse_args()
    repo, output = args.repo.resolve(), args.output_dir.resolve()
    schedule = freeze(repo, args.plan, output, resume=args.resume)
    if args.select_design and args.select_design not in {
        task["design_id"] for task in schedule["tasks"]
    }:
        parser.error("Selected design is not in the frozen plan")
    if args.select_design and args.dry_run:
        parser.error("Do not filter preregistration; --select-design requires --execute")
    if args.select_trial and args.dry_run:
        parser.error("Dry-run must preregister the complete cohort")
    if args.select_trial and args.select_trial not in {
        task["trial_id"] for task in schedule["tasks"]
    }:
        parser.error("Trial ID is not present in the frozen 36-trial schedule")
    active_tasks = [
        task
        for task in schedule["tasks"]
        if (not args.select_design or task["design_id"] == args.select_design)
        and (not args.select_trial or task["trial_id"] == args.select_trial)
    ]
    if not active_tasks:
        parser.error("Selected design and trial do not match")
    resources = tomllib.loads(args.resources.read_text()) if args.resources else {}
    budget = budget_manifest(schedule, resources.get("pricing"))
    ready = readiness(repo, schedule, resources)
    projection(output / "manifests/budget.json", budget)
    projection(output / "manifests/readiness.json", ready)
    by_design = {d["design_id"]: d for d in ready["designs"]}
    if args.execute and any(not by_design[t["design_id"]]["blockers"] for t in active_tasks):
        from research.trial_runtime import execute_trials

        execute_trials(
            repo,
            output,
            schedule,
            resources,
            selected_design=args.select_design,
            selected_trial=args.select_trial,
        )
    for task in active_tasks:
        path = output / "trials" / f"{task['trial_id']}.json"
        if not path.exists():
            blockers = by_design[task["design_id"]]["blockers"] or ["DRY_RUN_NOT_DISPATCHED"]
            write_new(path, blocked_trial(task, blockers))
    print(
        json.dumps(
            {
                "status": "DRY_RUN" if args.dry_run else "EXECUTION_CHECKED",
                "budget": budget,
                "readiness": ready,
            },
            sort_keys=True,
        )
    )
    incomplete = any(
        read(output / "trials" / f"{task['trial_id']}.json")["status"] != "COMPLETED"
        for task in active_tasks
    )
    return 0 if args.dry_run else int(incomplete)


if __name__ == "__main__":
    raise SystemExit(main())
