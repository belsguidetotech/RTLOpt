"""Offline Coordinator -> Learner handoff for immutable replayed physical evidence."""

import hashlib
import json
from pathlib import Path

import pytest

from agents.candidate_handoff import build_evaluation_request
from agents.context import artifact_ref, load_design_context
from agents.coordinator import CoordinatorError, RTLOptCoordinator
from agents.physical_selection import classify_physical_evaluation
from agents.schemas import (
    CandidateProposal,
    EvaluationPolicy,
    EvaluationResult,
    FormalResult,
    MetricComparison,
    MetricResult,
    PPAComparison,
    StageResult,
)


@pytest.fixture
def setup(tmp_path: Path):
    design = tmp_path / "benchmarks" / "counter_12"
    design.mkdir(parents=True)
    (design / "design.toml").write_text(
        '[design]\nid = "counter_12"\nsource = "RTLLM"\nsource_kind = "open_source"\n'
        'top_module = "counter_12"\n[files]\nrtl = ["golden.v"]\n'
        'testbenches = ["tb.v"]\nspecification = "spec.txt"\n',
        encoding="utf-8",
    )
    (design / "golden.v").write_text("module counter_12; endmodule\n")
    (design / "tb.v").write_text("module tb; endmodule\n")
    (design / "spec.txt").write_text("spec\n")
    baseline = tmp_path / "baseline.json"
    baseline.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "created_at_utc": "2026-11-14T00:00:00Z",
                "overall_status": "PASS",
                "design": {"id": "counter_12", "top_module": "counter_12"},
                **{
                    name: {}
                    for name in (
                        "compilation",
                        "functional_validation",
                        "generic_synthesis",
                        "technology_mapping",
                        "formal_equivalence",
                        "physical_ppa",
                        "power",
                        "energy",
                        "reproducibility",
                    )
                },
            }
        )
    )
    context = load_design_context(design / "design.toml", baseline)
    policy = EvaluationPolicy(
        enabled_stages=(*EvaluationPolicy().enabled_stages, "physical_ppa"),
        required_gates=(*EvaluationPolicy().required_gates, "physical_ppa"),
        require_physical_ppa_for_eligibility=True,
    )
    output = tmp_path / "experiments"

    def coordinator():
        return RTLOptCoordinator(
            campaign_id="counter12-physical-review",
            context=context,
            policy=policy,
            output_dir=output,
            testbench_top="counter_12_tb",
            success_marker="Your Design Passed",
            max_iterations=100,
        )

    return context, policy, output, coordinator


def make_evaluation(
    setup, *, cid="111111111111", eid="review-01", area=356.592, fmax=446.961, power=0.0883645
):
    context, policy, output, _ = setup
    root = output / cid
    root.mkdir(parents=True, exist_ok=True)
    rtl = root / "candidate.v"
    rtl.write_text(f"module counter_12; wire a_{cid}; endmodule\n")
    golden = Path(context.golden_rtl_files[0].path)
    spec = Path(context.specification.path)
    baseline = Path(context.baseline_report.path)

    def digest(path):
        return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()

    proposal = CandidateProposal(
        candidate_id=cid,
        model="mock",
        reference_module="counter_12",
        reference_rtl=str(golden),
        spec_path=str(spec),
        baseline_report=str(baseline),
        rtl_path=str(rtl),
        hypothesis="reduce logic",
        parent_sha256=digest(golden),
        spec_sha256=digest(spec),
        baseline_report_sha256=digest(baseline),
        candidate_sha256=digest(rtl),
        finish_reason="stop",
        repair_count=0,
        preflight_status="PASS",
        preflight_error=None,
        validation_errors=[],
        status="GENERATED_PREFLIGHT_PASSED",
    )
    proposal_path = root / "proposal.json"
    proposal_path.write_text(proposal.model_dump_json())
    request, _ = build_evaluation_request(
        proposal_path,
        context=context,
        policy=policy,
        campaign_id="counter12-physical-review",
        evaluation_id=eid,
    )
    output_dir = root / "evaluations" / eid
    evidence_dir = output_dir / "evidence"
    evidence_dir.mkdir(parents=True)
    oracle = evidence_dir / "oracle.json"
    oracle.write_text(
        json.dumps(
            {
                "testbench_top": "counter_12_tb",
                "success_marker": "Your Design Passed",
                "testbench_hashes": [file.sha256 for file in context.testbenches],
            }
        )
    )
    raw = evidence_dir / "physical_ppa.json"
    raw.write_text("physical evidence\n")
    evidence_ref = artifact_ref(raw)
    baselines = {
        "final_stdcell_area_um2": 356.592,
        "setup_wns_ns": 7.76267,
        "hold_wns_ns": 0.00676154,
        "estimated_fmax_mhz": 446.961,
        "estimated_power_mw": 0.0883645,
    }
    candidates = dict(baselines)
    candidates.update(
        {"final_stdcell_area_um2": area, "estimated_fmax_mhz": fmax, "estimated_power_mw": power}
    )
    units = {
        "final_stdcell_area_um2": "um2",
        "setup_wns_ns": "ns",
        "hold_wns_ns": "ns",
        "estimated_fmax_mhz": "MHz",
        "estimated_power_mw": "mW",
    }
    comparables = {}
    for name, before in baselines.items():
        after = candidates[name]

        def measured(value):
            return MetricResult(
                status="MEASURED",
                value=value,
                unit=units[name],
                endpoint="post_route",
                method="OpenROAD paired reference",
                settings_sha256="a" * 64,
                evidence=evidence_ref,
            )

        comparables[name] = MetricComparison(
            status="COMPARABLE",
            baseline=measured(before),
            candidate=measured(after),
            absolute_change=after - before,
            relative_change_pct=100 * (after - before) / before,
        )
    result = EvaluationResult(
        request=request,
        evaluation_id=eid,
        campaign_id=request.campaign_id,
        attempt_id=request.attempt_id,
        candidate_id=cid,
        design_id=context.design_id,
        created_at_utc="2026-11-14T00:00:00Z",
        overall_status="ELIGIBLE",
        stages={
            name: StageResult(status="PASS")
            for name in (
                "input_validation",
                "compilation",
                "functional_simulation",
                "formal_equivalence",
                "generic_synthesis",
                "physical_ppa",
            )
        },
        formal_equivalence=FormalResult(status="PROVED"),
        ppa_comparison=PPAComparison(metrics=comparables),
        evidence=(artifact_ref(oracle), evidence_ref),
    )
    path = output_dir / "evaluation.json"
    path.write_text(result.model_dump_json(indent=2))
    return path, result


def test_zero_gain_creates_learning_but_no_winner(setup):
    path, _ = make_evaluation(setup)
    coordinator = setup[3]()
    output = coordinator.attach_completed_evaluation(path)
    assert output.evaluation.overall_status == "ELIGIBLE"
    assert output.disposition == "NO_GAIN"
    assert "unchanged" in output.learning.feedback_for_designer
    assert coordinator.best_candidate_id is None
    assert not coordinator.physical_pareto_front
    assert not output.already_attached
    assert coordinator.attach_completed_evaluation(path).already_attached
    assert len((setup[2] / "counter12-physical-review.jsonl").read_text().splitlines()) == 1
    restarted = setup[3]()
    assert restarted.best_candidate_id is None
    assert restarted.attach_completed_evaluation(path).already_attached


def test_real_ingestion_estimated_power_key_is_not_missing(setup):
    # The real paired ORFS ingester emits estimated_power_mw as a COMPARISON,
    # but power_mw as the single candidate metric. The selector reads only
    # the comparison namespace.
    _, result = make_evaluation(setup)
    assert "estimated_power_mw" in result.ppa_comparison.metrics
    assert "power_mw" not in result.ppa_comparison.metrics
    selection = classify_physical_evaluation(result)
    assert selection.status == "NO_GAIN"
    assert selection.improvements_pct["estimated_power_mw"] == 0


def test_preserve_exact_legacy_power_alias_bug_without_promoting(setup):
    path, _ = make_evaluation(setup)
    coordinator = setup[3]()
    assert coordinator.attach_completed_evaluation(path).disposition == "NO_GAIN"
    ledger = setup[2] / "counter12-physical-review.jsonl"
    entry = json.loads(ledger.read_text().strip())
    # Recreate one pre-hotfix audit event exactly. A restart must not rewrite
    # it, nor treat the outdated selection as evidence of improvement.
    entry["selection"] = {
        "status": "INCOMPLETE",
        "reason": "Missing comparable post-route metric: power_mw",
        "candidate_values": {},
        "improvements_pct": {},
        "settings_sha256": None,
    }
    stored = json.dumps(entry, sort_keys=True) + "\n"
    ledger.write_text(stored)
    restarted = setup[3]()
    assert ledger.read_text() == stored
    assert restarted.best_candidate_id is None
    assert restarted.physical_pareto_front == []
    old = restarted.attach_completed_evaluation(path)
    assert old.already_attached is True
    assert old.disposition == "INCOMPLETE"  # preserved historical event

    # A new immutable evaluation ID is correctly classified and appended.
    new_path, _ = make_evaluation(setup, eid="review-02")
    new = restarted.attach_completed_evaluation(new_path)
    assert new.disposition == "NO_GAIN"
    assert new.learning.next_action == "REVIEW_TRADEOFF"
    assert len(ledger.read_text().splitlines()) == 2


def test_nonregressing_gain_promoted_with_pareto_ranking(setup):
    first, _ = make_evaluation(setup, cid="111111111111", eid="first", area=350)
    second, _ = make_evaluation(setup, cid="222222222222", eid="second", area=340)
    coordinator = setup[3]()
    assert coordinator.attach_completed_evaluation(first).disposition == "IMPROVEMENT"
    assert coordinator.best_candidate_id == "111111111111"
    assert coordinator.attach_completed_evaluation(second).disposition == "IMPROVEMENT"
    assert coordinator.best_candidate_id == "222222222222"
    assert len(coordinator.physical_pareto_front) == 1
    assert setup[3]().best_candidate_id == "222222222222"


def test_tradeoff_not_promoted(setup):
    path, result = make_evaluation(setup, area=345, power=0.1)
    assert classify_physical_evaluation(result).status == "TRADEOFF"
    coordinator = setup[3]()
    output = coordinator.attach_completed_evaluation(path)
    assert output.disposition == "TRADEOFF"
    assert "regression" in output.learning.feedback_for_designer
    assert coordinator.best_candidate_id is None


def test_distinct_improvements_both_remain_pareto_choices(setup):
    area, _ = make_evaluation(setup, cid="111111111111", eid="area", area=340)
    speed, _ = make_evaluation(setup, cid="222222222222", eid="speed", fmax=450)
    coordinator = setup[3]()
    coordinator.attach_completed_evaluation(area)
    result = coordinator.attach_completed_evaluation(speed)
    assert set(result.pareto_candidate_ids) == {"111111111111", "222222222222"}
    assert coordinator.best_candidate_id is None


def test_modified_oracle_rejected_without_learning_or_ledger(setup):
    path, _ = make_evaluation(setup)
    (path.parent / "evidence" / "oracle.json").write_text("{}")
    with pytest.raises(CoordinatorError, match="oracle"):
        setup[3]().attach_completed_evaluation(path)
    assert not (setup[2] / "counter12-physical-review.jsonl").exists()


def test_missing_physical_evidence_rejected_without_promotion(setup):
    path, _ = make_evaluation(setup)
    (path.parent / "evidence" / "physical_ppa.json").unlink()
    with pytest.raises(CoordinatorError, match="evidence"):
        setup[3]().attach_completed_evaluation(path)
    assert not (setup[2] / "counter12-physical-review.jsonl").exists()


def test_missing_or_changed_ledger_referenced_report_fails_closed(setup):
    path, _ = make_evaluation(setup)
    setup[3]().attach_completed_evaluation(path)
    path.write_text(path.read_text() + " ")
    with pytest.raises(CoordinatorError, match="evidence has changed"):
        setup[3]()


def test_no_ledger_event_counts_as_designer_iteration(setup):
    path, _ = make_evaluation(setup)
    coordinator = setup[3]()
    coordinator.attach_completed_evaluation(path)
    assert coordinator._iterations_run == 0
    assert setup[3]()._iterations_run == 0


def test_learning_feedback_bootstraps_next_campaign(setup):
    from agents.physical_feedback import load_attached_feedback

    path, _ = make_evaluation(setup)
    attachment = setup[3]().attach_completed_evaluation(path)
    record_path = setup[2] / "111111111111" / "learning" / "review-01" / "learning.json"
    feedback = load_attached_feedback(record_path, context=setup[0], output_dir=setup[2])
    assert feedback == attachment.learning.feedback_for_designer
    with pytest.raises(CoordinatorError, match="ledger hashes"):
        original = record_path.read_text()
        record_path.write_text(original + " ")
        load_attached_feedback(record_path, context=setup[0], output_dir=setup[2])


def test_modified_selection_in_ledger_rejected_on_restart(setup):
    path, _ = make_evaluation(setup)
    setup[3]().attach_completed_evaluation(path)
    ledger = setup[2] / "counter12-physical-review.jsonl"
    entry = json.loads(ledger.read_text().strip())
    entry["selection"]["status"] = "IMPROVEMENT"
    ledger.write_text(json.dumps(entry) + "\n")
    with pytest.raises(CoordinatorError, match="selection ledger"):
        setup[3]()


def test_attach_cli_outputs_no_gain_and_learning_path(setup, monkeypatch, capsys):
    import sys

    from scripts.physical.attach_evaluation import main

    path, _ = make_evaluation(setup)
    context = setup[0]
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "attach_evaluation",
            "--evaluation",
            str(path),
            "--manifest",
            context.manifest.path,
            "--baseline-report",
            context.baseline_report.path,
            "--output-dir",
            str(setup[2]),
            "--testbench-top",
            "counter_12_tb",
            "--success-marker",
            "Your Design Passed",
        ],
    )
    assert main() == 0
    output = json.loads(capsys.readouterr().out)
    assert output["physical_selection"] == "NO_GAIN"
    assert output["best_physical_candidate_id"] is None
    assert Path(output["learning_path"]).is_file()
