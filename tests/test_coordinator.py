"""Tests for RTLOpt coordinator candidate selection."""

import hashlib
from pathlib import Path

from agents.coordinator import RTLOptCoordinator
from agents.schemas import ArtifactRef, DesignContext, EvaluationPolicy


def _artifact(path: Path, contents: str) -> ArtifactRef:
    """Create a test artifact with its real SHA-256 hash."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")

    return ArtifactRef(
        path=str(path.resolve()),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def test_best_candidate_selection(tmp_path: Path) -> None:
    """Only verified candidates can improve the best area."""
    benchmark = tmp_path / "benchmark"

    context = DesignContext(
        design_id="counter_12",
        source="test",
        source_kind="test",
        top_module="counter_12",
        manifest=_artifact(
            benchmark / "design.toml",
            '[design]\nid = "counter_12"\n',
        ),
        golden_rtl_files=(
            _artifact(
                benchmark / "golden.v",
                "module counter_12; endmodule\n",
            ),
        ),
        baseline_report=_artifact(
            tmp_path / "baseline.json",
            "{}\n",
        ),
    )

    coordinator = RTLOptCoordinator(
        campaign_id="best-candidate-test",
        context=context,
        policy=EvaluationPolicy(),
        output_dir=tmp_path / "experiments",
        testbench_top="counter_12_tb",
        success_marker="Passed!",
    )

    assert coordinator.best_candidate_id is None
    assert coordinator.best_metrics is None

    coordinator._update_best_candidate("cand1", {"status": "VERIFIED", "area": 100})
    assert coordinator.best_candidate_id == "cand1"
    assert coordinator.best_metrics["area"] == 100

    coordinator._update_best_candidate("cand2", {"status": "VERIFIED", "area": 150})
    assert coordinator.best_candidate_id == "cand1"

    coordinator._update_best_candidate("cand3", {"status": "VERIFIED", "area": 50})
    assert coordinator.best_candidate_id == "cand3"
    assert coordinator.best_metrics["area"] == 50

    coordinator._update_best_candidate("cand4", {"status": "FAIL", "area": 10})
    assert coordinator.best_candidate_id == "cand3"

    coordinator._update_best_candidate("cand5", {"status": "VERIFIED"})
    assert coordinator.best_candidate_id == "cand3"
