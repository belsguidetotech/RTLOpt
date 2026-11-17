"""Research collector contract tests with synthetic, hash-verified evaluation files."""

import hashlib
import json
from pathlib import Path

import pytest

from agents.schemas import (
    ArtifactRef,
    CandidateArtifact,
    CandidateProposal,
    DesignContext,
    EvaluationPolicy,
    EvaluationRequest,
    EvaluationResult,
    FormalResult,
    MetricComparison,
    MetricResult,
    PPAComparison,
    StageResult,
)
from research.collect import collect
from research.summarize import summarize


def _ref(path: Path, content: str | None = None) -> ArtifactRef:
    if content is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return ArtifactRef(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def _fixture(tmp_path):
    golden = _ref(tmp_path / "golden.v", "module counter; endmodule\n")
    candidate = _ref(tmp_path / "candidate.v", "module counter; wire a; endmodule\n")
    manifest = _ref(tmp_path / "design.toml", "[design]\nid='counter'\n")
    baseline = _ref(tmp_path / "baseline.json", "{}\n")
    spec = _ref(tmp_path / "spec.txt", "Counter specification.\n")
    proposal = CandidateProposal(
        candidate_id="abc123abc123",
        model="example/model",
        reference_module="counter",
        reference_rtl=golden.path,
        spec_path=spec.path,
        baseline_report=baseline.path,
        rtl_path=candidate.path,
        hypothesis="Reduce logic",
        parent_sha256=golden.sha256,
        spec_sha256=spec.sha256,
        baseline_report_sha256=baseline.sha256,
        candidate_sha256=candidate.sha256,
        finish_reason="stop",
        repair_count=0,
        preflight_status="PASS",
        preflight_error=None,
        validation_errors=[],
        status="GENERATED_PREFLIGHT_PASSED",
    )
    proposal_ref = _ref(tmp_path / "proposal.json", proposal.model_dump_json())
    context = DesignContext(
        design_id="counter",
        source="test",
        source_kind="test",
        top_module="counter",
        manifest=manifest,
        golden_rtl_files=(golden,),
        specification=spec,
        baseline_report=baseline,
    )
    artifact = CandidateArtifact(
        candidate_id=proposal.candidate_id,
        design_id="counter",
        top_module="counter",
        source_format="designer_proposal",
        rtl_files=(candidate,),
        proposal=proposal_ref,
    )
    policy = EvaluationPolicy(
        enabled_stages=(
            "input_validation",
            "compilation",
            "functional_simulation",
            "formal_equivalence",
            "generic_synthesis",
            "physical_ppa",
        ),
        required_gates=(
            "compilation",
            "functional_simulation",
            "formal_equivalence",
            "physical_ppa",
        ),
        require_physical_ppa_for_eligibility=True,
    )
    request = EvaluationRequest(
        evaluation_id="eval-01",
        campaign_id="research-01",
        attempt_id="attempt-01",
        candidate=artifact,
        design_context=context,
        policy=policy,
    )
    evidence = _ref(tmp_path / "physical.log", "PPA PASS\n")
    ppa = {}
    comp = {}
    for name, baseline_value in {
        "final_stdcell_area_um2": 350.0,
        "setup_wns_ns": 7.0,
        "hold_wns_ns": 0.1,
        "estimated_fmax_mhz": 400.0,
        "estimated_power_mw": 0.1,
    }.items():
        measured = MetricResult(
            status="MEASURED",
            value=baseline_value,
            unit="unit",
            endpoint="post_route",
            method="fake-ORFS",
            settings_sha256="f" * 64,
            evidence=evidence,
        )
        comparison = MetricComparison(
            status="COMPARABLE",
            baseline=measured,
            candidate=measured,
            absolute_change=0,
            relative_change_pct=0,
        )
        ppa[name] = comparison
        comp[name] = {
            "status": "COMPARABLE",
            "baseline": baseline_value,
            "candidate": baseline_value,
            "settings_sha256": "f" * 64,
        }
    result = EvaluationResult(
        request=request,
        evaluation_id="eval-01",
        campaign_id="research-01",
        attempt_id="attempt-01",
        candidate_id=proposal.candidate_id,
        design_id="counter",
        created_at_utc="2026-11-14T12:00:00+00:00",
        overall_status="ELIGIBLE",
        stages={
            "compilation": StageResult(status="PASS"),
            "functional_simulation": StageResult(status="PASS"),
            "formal_equivalence": StageResult(status="PASS"),
            "physical_ppa": StageResult(status="PASS"),
        },
        formal_equivalence=FormalResult(status="PROVED"),
        ppa_comparison=PPAComparison(metrics=ppa),
    )
    eval_path = tmp_path / "evaluation.json"
    eval_path.write_text(result.model_dump_json(), encoding="utf-8")
    comp_path = tmp_path / "comparison.json"
    comp_path.write_text(
        json.dumps(
            {
                "status": "PASS",
                "run_id": "43636084438",
                "candidate_rtl_sha256": candidate.sha256,
                "golden_rtl_sha256": golden.sha256,
                "metrics": comp,
            }
        ),
        encoding="utf-8",
    )
    result = result.model_copy(update={"evidence": (_ref(comp_path),)})
    eval_path.write_text(result.model_dump_json(), encoding="utf-8")
    return eval_path, comp_path, candidate


def test_collect_auditable_no_gain(tmp_path):
    ev, comparison, _ = _fixture(tmp_path)
    record = collect(
        evaluation=ev, comparison=comparison, trial_id="t001", split="pilot", method="full-loop"
    )
    assert record["physical_selection"] == "NO_GAIN"
    assert record["physical_run_id"] == "43636084438"
    assert record["formal_pass"] is True
    assert record["energy_status"] == "NOT_MEASURED"
    assert record["inference_provenance"] == "UNAVAILABLE"
    assert record["ppa_metrics"]["estimated_power_mw"]["relative_change_pct"] == 0


def test_collect_detects_tampered_candidate(tmp_path):
    ev, comparison, candidate = _fixture(tmp_path)
    Path(candidate.path).write_text("module broken; endmodule\n")
    with pytest.raises(ValueError, match="altered artifact"):
        collect(
            evaluation=ev, comparison=comparison, trial_id="t001", split="pilot", method="full-loop"
        )


def test_collect_detects_mismatched_physical_comparison(tmp_path):
    ev, comparison, _ = _fixture(tmp_path)
    obj = json.loads(comparison.read_text())
    obj["metrics"]["estimated_power_mw"]["candidate"] = 900
    comparison.write_text(json.dumps(obj))
    with pytest.raises(ValueError, match="metric mismatch"):
        collect(
            evaluation=ev, comparison=comparison, trial_id="t001", split="pilot", method="full-loop"
        )


def test_same_physical_run_does_not_count_twice(tmp_path):
    ev, comparison, _ = _fixture(tmp_path)
    first = collect(
        evaluation=ev, comparison=comparison, trial_id="t001", split="pilot", method="full-loop"
    )
    second = {**first, "trial_id": "t002", "evaluation_id": "replay-02"}
    (tmp_path / "record1.json").write_text(json.dumps(first))
    (tmp_path / "record2.json").write_text(json.dumps(second))
    with pytest.raises(ValueError, match="replayed physical run"):
        summarize([tmp_path / "record1.json", tmp_path / "record2.json"])


def test_one_trial_no_confidence_interval(tmp_path):
    ev, comparison, _ = _fixture(tmp_path)
    record = collect(
        evaluation=ev, comparison=comparison, trial_id="t001", split="pilot", method="full-loop"
    )
    path = tmp_path / "record.json"
    path.write_text(json.dumps(record))
    trials, summary = summarize([path])
    assert len(trials) == 1
    assert summary[0]["attempts"] == 1
    assert summary[0]["nonregressing_improvements"] == 0
    assert summary[0]["confidence_interval"] is None
    assert summary[0]["estimated_power_mw_mean_candidate_minus_baseline_pct"] == 0


def test_run_id_cannot_be_replayed_under_new_candidate_or_design(tmp_path):
    ev, comparison, _ = _fixture(tmp_path)
    first = collect(
        evaluation=ev, comparison=comparison, trial_id="t001", split="pilot", method="full-loop"
    )
    other = {
        **first,
        "trial_id": "t002",
        "design_id": "different-design",
        "candidate_sha256": "b" * 64,
    }
    paths = [tmp_path / "first.json", tmp_path / "other.json"]
    for path, value in zip(paths, (first, other), strict=True):
        path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="replayed physical run"):
        summarize(paths)
