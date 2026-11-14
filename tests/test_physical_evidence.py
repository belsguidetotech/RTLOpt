"""Downloaded paired-ORFS artifacts must be independently verified before ingestion."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from agents.context import artifact_ref, sha256_file
from agents.evaluation_engine import EvaluationEngine
from agents.physical_evidence import PhysicalEvidenceError, ingest_paired_ppa
from agents.schemas import CandidateArtifact, DesignContext, EvaluationPolicy, EvaluationRequest
from rtlbaseline.backends.orfs_pair import GATES, METRICS, _settings


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _json_write(path: Path, data: dict) -> Path:
    return _write(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def _result(flow: Path, label: str) -> dict:
    nickname = "counter_12_" + label
    output = flow / "logs" / "sky130hd" / nickname / "base" / "6_report.json"
    report = json.loads(output.read_text())
    gds = flow / "results" / "sky130hd" / nickname / "base" / "6_final.gds"
    return {
        "physical_ppa": {
            "status": "PASS",
            "clock_period_ns": 10.0,
            "final_stdcell_area_um2": report["area"],
            "setup_wns_ns": report["setup"],
            "hold_wns_ns": report["hold"],
            "estimated_fmax_mhz": report["fmax"],
            "evidence": {
                "final_metrics": {"path": str(output), "sha256": sha256_file(output)},
                "final_gds": {"path": str(gds), "sha256": sha256_file(gds)},
            },
        },
        "power": {"status": "ESTIMATED", "activity_annotated": False, "power_mw": report["power"]},
        "reproducibility": {
            "github_actions_run_id": "12345",
            "github_actions_commit_sha": "d" * 40,
            "openroad_container_image": "openroad/orfs@sha256:" + "b" * 64,
        },
    }


@pytest.fixture
def physical_fixture(tmp_path: Path):
    repo = tmp_path / "RTLOpt"
    golden = _write(repo / "benchmarks/golden.v", "module verified_counter_12; endmodule\n")
    candidate = _write(
        repo / "physical/candidates/candidate.v", "module verified_counter_12; wire x; endmodule\n"
    )
    config = _write(repo / "physical/openroad/counter_12/config.mk", "export PLATFORM = sky130hd\n")
    sdc = _write(
        repo / "physical/openroad/counter_12/constraint.sdc", "create_clock -period 10.0\n"
    )
    pins = repo / "configs/toolchains/openroad_orfs.toml"
    _write(
        pins,
        (
            'schema_version = "1.0"\n'
            '[source]\ncommit = "' + "a" * 40 + '"\n'
            '[container]\nimage = "openroad/orfs@sha256:' + "b" * 64 + '"\n'
            '[design]\nid = "counter_12"\ntop_module = "verified_counter_12"\n'
            'rtl = "benchmarks/golden.v"\nrtl_sha256 = "' + sha256_file(golden) + '"\n'
            'config = "physical/openroad/counter_12/config.mk"\n'
            'constraints = "physical/openroad/counter_12/constraint.sdc"\n'
            '[physical]\nplatform = "sky130hd"\nflow_variant = "base"\nclock_period_ns = 10.0\n'
            '[technology]\ncorner = "tt_025C_1v80"\nliberty_sha256 = "' + "c" * 64 + '"\n'
        ),
    )
    hashes = {
        "golden": sha256_file(golden),
        "config": sha256_file(config),
        "sdc": sha256_file(sdc),
        "liberty": "c" * 64,
    }
    import tomllib

    with pins.open("rb") as f:
        settings = _settings(tomllib.load(f), hashes)
    artifact_root = tmp_path / "downloaded-artifact"
    flow = artifact_root / "OpenROAD-flow-scripts" / "flow"
    for label, area in (("baseline", 100.0), ("candidate", 90.0)):
        nickname = "counter_12_" + label
        _json_write(
            flow / "logs" / "sky130hd" / nickname / "base" / "6_report.json",
            {
                "area": area,
                "setup": 1.0,
                "hold": 0.1,
                "fmax": 200.0,
                "power": 1.0 if label == "baseline" else 0.9,
            },
        )
        _write(
            flow / "results" / "sky130hd" / nickname / "base" / "6_final.gds", "fake-GDS-" + label
        )

    verification_path = artifact_root / "physical-evidence/verification/verification.json"
    _json_write(
        verification_path,
        {
            "status": "PASS",
            "golden_sha256": hashes["golden"],
            "candidate_sha256": sha256_file(candidate),
            "testbench_top": "counter_12_tb",
            "success_marker": "Your Design Passed",
            "stages": {gate: {"status": "PASS"} for gate in GATES},
        },
    )
    manifest = {
        "schema_version": "1.0",
        "status": "PREPARED",
        "design_id": "counter_12",
        "top_module": "verified_counter_12",
        "candidate_path": "physical/candidates/candidate.v",
        "golden_rtl_sha256": hashes["golden"],
        "candidate_rtl_sha256": sha256_file(candidate),
        "verification_sha256": sha256_file(verification_path),
        "settings_sha256": settings,
        "source_commit": "a" * 40,
        "container_image": "openroad/orfs@sha256:" + "b" * 64,
        "input_hashes": hashes,
        "platform": "sky130hd",
        "flow_variant": "base",
        "clock_period_ns": 10.0,
        "liberty_sha256": "c" * 64,
        "design_nicknames": {label: "counter_12_" + label for label in ("baseline", "candidate")},
    }
    manifest_path = _json_write(artifact_root / "physical-evidence/inputs.json", manifest)
    before, after = (_result(flow, label) for label in ("baseline", "candidate"))
    metrics = {}
    for name, (unit, endpoint, method) in METRICS.items():
        metric_field = "power_mw" if name == "estimated_power_mw" else name
        outer = "power" if name == "estimated_power_mw" else "physical_ppa"
        b = before[outer][metric_field]
        c = after[outer][metric_field]
        metrics[name] = {
            "status": "COMPARABLE",
            "unit": unit,
            "endpoint": endpoint,
            "method": method,
            "settings_sha256": settings,
            "baseline": b,
            "candidate": c,
            "absolute_change": c - b,
            "relative_change_pct": 100 * (c - b) / b if b else None,
        }
    report_path = _json_write(
        artifact_root / "physical-evidence/comparison.json",
        {
            "schema_version": "1.0",
            "status": "PASS",
            "design_id": "counter_12",
            "candidate_path": manifest["candidate_path"],
            "golden_rtl_sha256": hashes["golden"],
            "candidate_rtl_sha256": sha256_file(candidate),
            "verification_sha256": sha256_file(verification_path),
            "manifest_sha256": sha256_file(manifest_path),
            "settings_sha256": settings,
            "run_id": "12345",
            "repo_commit": "d" * 40,
            "container_image": manifest["container_image"],
            "orfs_commit": manifest["source_commit"],
            "physical_evidence": {"baseline": before, "candidate": after},
            "metrics": metrics,
            "energy": {"status": "NOT_MEASURED"},
        },
    )
    context = DesignContext(
        design_id="counter_12",
        source="RTLLM",
        source_kind="open_source",
        top_module="verified_counter_12",
        manifest=artifact_ref(_write(repo / "benchmarks/design.toml", "[design]\n")),
        golden_rtl_files=(artifact_ref(golden),),
        baseline_report=artifact_ref(_write(repo / "baseline.json", "{}\n")),
    )
    candidate_artifact = CandidateArtifact(
        candidate_id="abcdef123456",
        design_id="counter_12",
        top_module="verified_counter_12",
        source_format="rtl_files",
        rtl_files=(artifact_ref(candidate),),
    )
    policy = EvaluationPolicy(
        enabled_stages=(
            "input_validation",
            "compilation",
            "functional_simulation",
            "formal_equivalence",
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
        evaluation_id="eval-001",
        campaign_id="campaign-001",
        attempt_id="abcdef123456",
        design_context=context,
        candidate=candidate_artifact,
        policy=policy,
    )
    return request, report_path, artifact_root, pins, flow


def _ingest(bundle):
    request, comparison, root, pins, _ = bundle
    with patch(
        "agents.physical_evidence.parse_openroad_artifact",
        side_effect=lambda flow, **kwargs: _result(
            Path(flow), kwargs["design_nickname"].rsplit("_", 1)[-1]
        ),
    ):
        return ingest_paired_ppa(
            request,
            comparison_path=comparison,
            artifact_root=root,
            pins_path=pins,
            testbench_top="counter_12_tb",
            success_marker="Your Design Passed",
        )


def _rewrite(path: Path, updater):
    data = json.loads(path.read_text())
    updater(data)
    _json_write(path, data)


def test_ingests_verified_physical_metrics(physical_fixture):
    stage, metrics, comparison, evidence = _ingest(physical_fixture)
    assert stage.status == "PASS"
    assert comparison.metrics["final_stdcell_area_um2"].absolute_change == -10
    assert comparison.metrics["final_stdcell_area_um2"].relative_change_pct == -10
    assert metrics["power_mw"].value == 0.9
    assert metrics["power_mw"].endpoint == "post_route"
    assert len(evidence) == 7


def test_rejects_changed_candidate_source(physical_fixture):
    request, _, _, _, _ = physical_fixture
    Path(request.candidate.rtl_files[0].path).write_text("module malicious; endmodule\n")
    with pytest.raises(PhysicalEvidenceError, match="SHA-256"):
        _ingest(physical_fixture)


def test_rejects_changed_physical_report(physical_fixture):
    _, _, _, _, flow = physical_fixture
    _json_write(
        flow / "logs/sky130hd/counter_12_candidate/base/6_report.json",
        {"area": 10, "setup": 1, "hold": 0.1, "fmax": 200, "power": 0.9},
    )
    with pytest.raises(PhysicalEvidenceError, match="SHA-256"):
        _ingest(physical_fixture)


def test_rejects_wrong_settings(physical_fixture):
    _, comparison, _, _, _ = physical_fixture
    _rewrite(comparison, lambda data: data.update(settings_sha256="f" * 64))
    with pytest.raises(PhysicalEvidenceError, match="settings"):
        _ingest(physical_fixture)


def test_rejects_changed_testbench_oracle(physical_fixture):
    _, _, root, _, _ = physical_fixture
    _rewrite(
        root / "physical-evidence/verification/verification.json",
        lambda data: data.update(success_marker="Wrong marker"),
    )
    with pytest.raises(PhysicalEvidenceError, match="oracle"):
        _ingest(physical_fixture)


def test_rejects_unproved_candidate(physical_fixture):
    _, _, root, _, _ = physical_fixture
    path = root / "physical-evidence/verification/verification.json"
    _rewrite(path, lambda data: data["stages"]["formal_equivalence"].update(status="NOT_PROVEN"))
    with pytest.raises(PhysicalEvidenceError, match="formal_equivalence"):
        _ingest(physical_fixture)


def test_rejects_manipulated_delta(physical_fixture):
    _, comparison, _, _, _ = physical_fixture
    _rewrite(
        comparison,
        lambda data: data["metrics"]["final_stdcell_area_um2"].update(absolute_change=-99),
    )
    with pytest.raises(PhysicalEvidenceError, match="measurement"):
        _ingest(physical_fixture)


def test_rejects_missing_physical_artifact(physical_fixture):
    _, _, _, _, flow = physical_fixture
    (flow / "results/sky130hd/counter_12_candidate/base/6_final.gds").unlink()
    with pytest.raises((FileNotFoundError, PhysicalEvidenceError)):
        _ingest(physical_fixture)


class FakeAdapter:
    def run_compilation(self, **kwargs):
        return {"status": "PASS"}

    def run_simulation(self, **kwargs):
        return {"status": "PASS"}

    def run_formal(self, **kwargs):
        return {"status": "PASS"}

    def run_generic_synthesis(self, **kwargs):
        return {"status": "PASS"}


def _evaluate(bundle, *, physical=True, formal_proved=True):
    request, comparison, root, pins, _ = bundle

    class Adapter(FakeAdapter):
        def run_formal(self, **kwargs):
            return {"status": "PASS" if formal_proved else "NOT_PROVEN"}

    (root / "candidate-eval").mkdir(parents=True, exist_ok=False)
    with patch(
        "agents.physical_evidence.parse_openroad_artifact",
        side_effect=lambda flow, **kwargs: _result(
            Path(flow), kwargs["design_nickname"].rsplit("_", 1)[-1]
        ),
    ):
        return EvaluationEngine(adapter_factory=lambda request, candidate_root: Adapter()).evaluate(
            request,
            candidate_root=root / "candidate-eval",
            testbench_top="counter_12_tb",
            success_marker="Your Design Passed",
            physical_comparison=comparison if physical else None,
            physical_artifact_root=root if physical else None,
            physical_pins=pins if physical else None,
        )


def test_evaluator_reaches_eligible_with_verified_bundle(physical_fixture):
    result, path = _evaluate(physical_fixture)
    assert result.overall_status == "ELIGIBLE"
    assert result.stages["physical_ppa"].status == "PASS"
    assert result.ppa_comparison.metrics["final_stdcell_area_um2"].status == "COMPARABLE"
    assert path.is_file()


def test_evaluator_does_not_promote_missing_evidence(physical_fixture):
    result, _ = _evaluate(physical_fixture, physical=False)
    assert result.stages["physical_ppa"].status == "NOT_RUN"
    assert result.overall_status == "INCOMPLETE"
    assert result.metrics["power_mw"].status == "NOT_MEASURED"


def test_evaluator_does_not_promote_unproved_candidate(physical_fixture):
    result, _ = _evaluate(physical_fixture, formal_proved=False)
    assert result.stages["formal_equivalence"].status == "INCONCLUSIVE"
    assert result.stages["physical_ppa"].status == "NOT_RUN"
    assert result.overall_status == "UNVERIFIED"


def test_evaluator_returns_error_on_tampered_comparison(physical_fixture):
    _, comparison, _, _, _ = physical_fixture
    _rewrite(comparison, lambda data: data.update(settings_sha256="f" * 64))
    result, _ = _evaluate(physical_fixture)
    assert result.stages["physical_ppa"].status == "ERROR"
    assert result.overall_status == "ERROR"


def test_optional_physical_evidence_error_never_promotes_mapped_candidate(physical_fixture):
    request, comparison, root, pins, _ = physical_fixture
    policy = request.policy.model_copy(
        update={
            "required_gates": ("compilation", "functional_simulation", "formal_equivalence"),
            "require_physical_ppa_for_eligibility": False,
        }
    )
    request = request.model_copy(update={"policy": policy})
    _rewrite(comparison, lambda data: data.update(settings_sha256="f" * 64))
    (root / "candidate-eval").mkdir()
    engine = EvaluationEngine(adapter_factory=lambda req, candidate_root: FakeAdapter())
    result, _ = engine.evaluate(
        request,
        candidate_root=root / "candidate-eval",
        testbench_top="counter_12_tb",
        success_marker="Your Design Passed",
        physical_comparison=comparison,
        physical_artifact_root=root,
        physical_pins=pins,
    )
    assert result.overall_status == "ERROR"
    assert result.stages["physical_ppa"].status == "ERROR"


def test_partial_physical_inputs_report_an_error(physical_fixture):
    request, comparison, root, _, _ = physical_fixture
    (root / "candidate-eval").mkdir()
    engine = EvaluationEngine(adapter_factory=lambda req, candidate_root: FakeAdapter())
    result, _ = engine.evaluate(
        request,
        candidate_root=root / "candidate-eval",
        testbench_top="counter_12_tb",
        success_marker="Your Design Passed",
        physical_comparison=comparison,
    )
    assert result.overall_status == "ERROR"
    assert result.stages["physical_ppa"].status == "ERROR"


def test_real_openroad_parser_with_complete_synthetic_artifacts(physical_fixture):
    """Exercise the real parser using a minimal, synthetic ORFS report layout."""
    from rtlbaseline.backends.openroad import parse_openroad_artifact

    request, comparison, root, pins, flow = physical_fixture
    before_after = {}
    for label, area in (("baseline", 100.0), ("candidate", 90.0)):
        nickname = "counter_12_" + label
        rel = Path("sky130hd") / nickname / "base"
        log = flow / "logs" / rel
        reports = flow / "reports" / rel
        results = flow / "results" / rel
        power = 0.001 if label == "baseline" else 0.0009
        _json_write(
            log / "1_synth.json",
            {
                "synth__design__instance__area__stdcell": area * 0.8,
                "synth__design__instance__count__stdcell": 12,
            },
        )
        _json_write(
            log / "6_report.json",
            {
                "finish__design__instance__area__stdcell": area,
                "finish__design__instance__count__stdcell": 70,
                "finish__design__instance__count__class:tap_cell": 1,
                "finish__design__instance__count__class:fill_cell": 2,
                "finish__design__core__area": 5000,
                "finish__design__die__area": 6000,
                "finish__design__instance__utilization__stdcell": 0.5,
                "finish__timing__fmax": 200000000,
                "finish__power__total": power,
                "finish__power__internal__total": power * 0.4,
                "finish__power__switching__total": power * 0.4,
                "finish__power__leakage__total": power * 0.2,
                "finish__timing__setup__ws": 1.0,
                "finish__timing__hold__ws": 0.1,
                "finish__timing__drv__setup_violation_count": 0,
                "finish__timing__drv__hold_violation_count": 0,
                "finish__flow__errors__count": 0,
            },
        )
        _json_write(
            log / "5_2_route.json",
            {
                "detailedroute__route__drc_errors": 0,
                "detailedroute__antenna__violating__nets": 0,
                "detailedroute__antenna__violating__pins": 0,
            },
        )
        _write(
            log / "6_final_lec_check.log", "SAT solver finished: UNSAT\nCircuits are IDENTICAL\n"
        )
        _write(reports / "6_finish.rpt", "finish critical path delay\n---\n4.1\n")
        _write(results / "6_final.v", "module verified_counter_12(input clk); endmodule\n")
        _write(results / "6_final.sdc", "create_clock -period 10.0 [get_ports clk]\n")
        before_after[label] = parse_openroad_artifact(
            flow,
            top_module=request.design_context.top_module,
            design_nickname=nickname,
            run_id="12345",
            source_commit_sha="d" * 40,
            container_image="openroad/orfs@sha256:" + "b" * 64,
        )
        assert before_after[label]["physical_ppa"]["status"] == "PASS"
    document = json.loads(comparison.read_text())
    document["physical_evidence"] = before_after
    for metric_key, (unit, endpoint, method) in METRICS.items():

        def value(label):
            parsed = before_after[label]
            if metric_key == "estimated_power_mw":
                return parsed["power"]["power_mw"]
            return parsed["physical_ppa"][metric_key]

        baseline_value, candidate_value = value("baseline"), value("candidate")
        delta = candidate_value - baseline_value
        document["metrics"][metric_key] = {
            "status": "COMPARABLE",
            "unit": unit,
            "endpoint": endpoint,
            "method": method,
            "settings_sha256": document["settings_sha256"],
            "baseline": baseline_value,
            "candidate": candidate_value,
            "absolute_change": delta,
            "relative_change_pct": 100 * delta / baseline_value if baseline_value else None,
        }
    _json_write(comparison, document)
    stage, metrics, ppa, refs = ingest_paired_ppa(
        request,
        comparison_path=comparison,
        artifact_root=root,
        pins_path=pins,
        testbench_top="counter_12_tb",
        success_marker="Your Design Passed",
    )
    assert stage.status == "PASS"
    assert metrics["final_stdcell_area_um2"].value == 90
    assert ppa.metrics["final_stdcell_area_um2"].relative_change_pct == -10
    assert len(refs) == 19


def test_invalid_verification_schema_is_rejected(physical_fixture):
    _, _, root, _, _ = physical_fixture
    _rewrite(
        root / "physical-evidence/verification/verification.json",
        lambda data: data.update(stages=[]),
    )
    with pytest.raises(PhysicalEvidenceError, match="stage evidence"):
        _ingest(physical_fixture)


def test_failing_physical_run_retains_failure_without_comparable_metrics(physical_fixture):
    request, comparison, root, pins, _ = physical_fixture
    document = json.loads(comparison.read_text())
    document["status"] = "FAIL"
    document["physical_evidence"]["candidate"]["physical_ppa"]["status"] = "FAIL"
    document["metrics"] = {
        name: {"status": "NOT_COMPARABLE", "reason": "Candidate physical run failed"}
        for name in METRICS
    }
    _json_write(comparison, document)

    def failing_parser(flow, **kwargs):
        label = kwargs["design_nickname"].rsplit("_", 1)[-1]
        parsed = _result(Path(flow), label)
        if label == "candidate":
            parsed["physical_ppa"]["status"] = "FAIL"
        return parsed

    with patch("agents.physical_evidence.parse_openroad_artifact", side_effect=failing_parser):
        stage, metrics, compared, _ = ingest_paired_ppa(
            request,
            comparison_path=comparison,
            artifact_root=root,
            pins_path=pins,
            testbench_top="counter_12_tb",
            success_marker="Your Design Passed",
        )
    assert stage.status == "FAIL"
    assert metrics == {}
    assert compared is None
