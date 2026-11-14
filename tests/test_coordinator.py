"""Coordinator lifecycle tests; routed-PPA ranking is in test_physical_coordination.py."""

import hashlib
from pathlib import Path

import pytest

from agents.coordinator import RTLOptCoordinator
from agents.schemas import ArtifactRef, DesignContext, EvaluationPolicy


def _artifact(path: Path, content: str) -> ArtifactRef:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return ArtifactRef(
        path=str(path.resolve()), sha256=hashlib.sha256(path.read_bytes()).hexdigest()
    )


def test_no_winner_without_verified_physical_improvement(tmp_path: Path):
    benchmark = tmp_path / "benchmarks"
    context = DesignContext(
        design_id="counter_12",
        source="test",
        source_kind="open_source",
        top_module="counter_12",
        manifest=_artifact(benchmark / "design.toml", '[design]\nid = "counter_12"\n'),
        golden_rtl_files=(_artifact(benchmark / "golden.v", "module counter_12; endmodule\n"),),
        baseline_report=_artifact(tmp_path / "baseline.json", "{}\n"),
    )
    coordinator = RTLOptCoordinator(
        campaign_id="physical-guard",
        context=context,
        policy=EvaluationPolicy(),
        output_dir=tmp_path / "experiments",
        testbench_top="tb",
        success_marker="Passed!",
    )
    assert coordinator.best_candidate_id is None
    assert coordinator.best_metrics is None
    assert coordinator.physical_pareto_front == []
    # No legacy method may promote a candidate based solely on an unproved area dict.
    assert not hasattr(coordinator, "_update_best_candidate")
    assert not hasattr(coordinator, "evaluate_candidate")


def test_coordinator_validates_campaign_id(tmp_path: Path):
    benchmark = tmp_path / "benchmarks"
    context = DesignContext(
        design_id="counter_12",
        source="test",
        source_kind="open_source",
        top_module="counter_12",
        manifest=_artifact(benchmark / "design.toml", '[design]\nid = "counter_12"\n'),
        golden_rtl_files=(_artifact(benchmark / "golden.v", "module counter_12; endmodule\n"),),
        baseline_report=_artifact(tmp_path / "baseline.json", "{}\n"),
    )
    with pytest.raises(ValueError, match="Campaign ID"):
        RTLOptCoordinator(
            campaign_id="../escape",
            context=context,
            policy=EvaluationPolicy(),
            output_dir=tmp_path / "experiments",
            testbench_top="tb",
            success_marker="Passed!",
        )
