"""Hermetic tests for research benchmark planning (no EDA or network)."""

import hashlib
from pathlib import Path

import pytest

from research.benchmark_harness import PlanError, build_schedule


def _save(root: Path, name: str, data: str) -> Path:
    f = root / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(data, encoding="utf-8")
    return f


def _repo(tmp_path: Path):
    _save(tmp_path, "design/rtl.v", "module top;endmodule\n")
    _save(tmp_path, "design/tb.v", "module tb;endmodule\n")
    _save(tmp_path, "design/spec.txt", "spec")
    _save(
        tmp_path,
        "design/design.toml",
        """
[design]
id = "counter_12"
source = "RTLLM"
source_kind = "open_source"
top_module = "top"
[files]
rtl = ["rtl.v"]
testbenches = ["tb.v"]
specification = "spec.txt"
""",
    )
    rtl_hash = hashlib.sha256((tmp_path / "design/rtl.v").read_bytes()).hexdigest()
    _save(
        tmp_path,
        "configs/toolchains/openroad_orfs.toml",
        f"""
[source]
commit = "{"a" * 40}"
[container]
image = "openroad/orfs@sha256:{"b" * 64}"
[design]
id = "counter_12"
top_module = "top"
rtl = "design/rtl.v"
rtl_sha256 = "{rtl_hash}"
[physical]
platform = "sky130hd"
flow_variant = "base"
""",
    )
    return tmp_path


def _plan(tmp_path: Path, *, extra: str = "", benches: str = ""):
    return _save(
        tmp_path,
        "plan.toml",
        f"""
[experiment]
schema_version = "1.0"
id = "pilot"
models = ["cohere/north-mini-code:free"]
arms = ["single_shot", "local_feedback", "physical_feedback"]
seeds = [11, 23]
max_attempts_per_trial = 3
max_physical_runs_per_trial = 2
max_model_calls_per_trial = 8
max_total_tokens_per_trial = 48000
max_eda_wall_seconds = 3600
{extra}
[inference]
backend = "openrouter"
endpoint = "https://openrouter.ai/api/v1"
provider = "cohere"
temperature = 0.0
max_hypothesis_tokens = 8192
max_output_tokens = 4096
[[benchmarks]]
id = "counter_12"
dataset = "RTLLM"
track = "physical_optimization"
split = "pilot"
manifest = "design/design.toml"
physical_profile = "configs/toolchains/openroad_orfs.toml"
adapter_validated = true
{benches}
""",
    )


def test_balanced_immutable_schedule(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    data = build_schedule(root, plan)
    assert data["task_count"] == 6
    assert len({t["trial_id"] for t in data["tasks"]}) == 6
    assert len({(t["arm"], t["seed_requested"]) for t in data["tasks"]}) == 6
    assert all(t["readiness"] == "ELIGIBLE_FOR_SCHEDULING" for t in data["tasks"])
    assert all(
        t["evaluation"] is None and t["status"] == "PLANNED_NOT_EXECUTED" for t in data["tasks"]
    )
    assert {t["max_physical_runs_for_scoring"] for t in data["tasks"]} == {2}
    assert all(
        t["physical_feedback_visible_to_designer"]
        for t in data["tasks"]
        if t["arm"] == "physical_feedback"
    )
    assert all(
        not t["physical_feedback_visible_to_designer"]
        for t in data["tasks"]
        if t["arm"] != "physical_feedback"
    )
    assert (
        data["input_fingerprint_sha256"] == build_schedule(root, plan)["input_fingerprint_sha256"]
    )
    assert (
        data["immutable_inputs"]["benchmarks"][0]["source_file_sha256"]["design/rtl.v"]
        == hashlib.sha256((root / "design/rtl.v").read_bytes()).hexdigest()
    )


def test_changed_rtl_changes_fingerprint(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    before = build_schedule(root, plan)["input_fingerprint_sha256"]
    (root / "design/rtl.v").write_text("module top; wire x; endmodule\n")
    after = build_schedule(root, plan)["input_fingerprint_sha256"]
    assert before != after


def test_path_traversal_rejected(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    plan.write_text(plan.read_text().replace('"design/design.toml"', '"../escape.toml"'))
    with pytest.raises(PlanError, match="Unsafe"):
        build_schedule(root, plan)


def test_duplicates_rejected(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root, extra='arms = ["single_shot", "single_shot"]')
    with pytest.raises(Exception):
        build_schedule(root, plan)


def test_missing_testbench_rejected(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    (root / "design/design.toml").write_text(
        (root / "design/design.toml")
        .read_text()
        .replace('testbenches = ["tb.v"]', "testbenches = []")
    )
    with pytest.raises(PlanError, match="testbench"):
        build_schedule(root, plan)


def test_unvalidated_new_physical_design_is_blocked(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    data = plan.read_text().replace('id = "counter_12"\ndataset', 'id = "new_design"\ndataset')
    data = data.replace("adapter_validated = true", "adapter_validated = true")
    (root / "design/design.toml").write_text(
        (root / "design/design.toml").read_text().replace('id = "counter_12"', 'id = "new_design"')
    )
    plan.write_text(data)
    result = build_schedule(root, plan)
    assert all(t["readiness"] == "BLOCKED_ADAPTER_NOT_VALIDATED" for t in result["tasks"])


def test_external_data_needs_pinned_revision(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    plan.write_text(plan.read_text().replace('dataset = "RTLLM"', 'dataset = "RTL-OPT"'))
    with pytest.raises(PlanError, match="source_revision"):
        build_schedule(root, plan)


def test_reflector_arm_preregistration(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    plan.write_text(plan.read_text().replace('"physical_feedback"]', '"reflector_curator"]'))
    with pytest.raises(PlanError, match="preregistered"):
        build_schedule(root, plan)


def test_inference_provider_is_required(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    plan.write_text(plan.read_text().replace('provider = "cohere"', 'provider = ""'))
    with pytest.raises(PlanError, match="provider"):
        build_schedule(root, plan)


def test_private_inference_credentials_rejected(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    plan.write_text(
        plan.read_text().replace(
            "https://openrouter.ai/api/v1", "https://username:password@openrouter.ai/api/v1"
        )
    )
    with pytest.raises(PlanError, match="endpoint"):
        build_schedule(root, plan)


def test_zero_ppa_budget_rejected_for_physical_track(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    plan.write_text(
        plan.read_text().replace(
            "max_physical_runs_per_trial = 2", "max_physical_runs_per_trial = 0"
        )
    )
    with pytest.raises(PlanError, match="post-route scoring"):
        build_schedule(root, plan)


def test_seed_budgets_and_readiness_stable(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    first = build_schedule(root, plan)
    second = build_schedule(root, plan)
    assert first["input_fingerprint_sha256"] == second["input_fingerprint_sha256"]
    assert sorted(t["trial_id"] for t in first["tasks"]) == sorted(
        t["trial_id"] for t in second["tasks"]
    )
    assert first["ready_trial_count"] == 6
    assert first["immutable_inputs"]["inference"]["model_revision_status"] == "PROVIDER_OPAQUE"


def test_data_leakage_identical_rtl_across_splits(tmp_path):
    root = _repo(tmp_path)
    plan = _plan(root)
    second = root / "other"
    second.mkdir()
    for filename in ("rtl.v", "tb.v", "spec.txt"):
        (second / filename).write_bytes((root / "design" / filename).read_bytes())
    (second / "design.toml").write_text(
        (root / "design" / "design.toml")
        .read_text()
        .replace('id = "counter_12"', 'id = "other_design"')
    )
    with plan.open("a") as out:
        out.write("""
[[benchmarks]]
id = "other_design"
dataset = "RTLLM"
track = "physical_optimization"
split = "test"
manifest = "other/design.toml"
physical_profile = "configs/toolchains/openroad_orfs.toml"
adapter_validated = false
""")
    with pytest.raises(PlanError, match="Identical RTL"):
        build_schedule(root, plan)
