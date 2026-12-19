"""Test the existing candidate adapter's single-edit bundle contract without EDA."""

import hashlib
import json
from pathlib import Path

import pytest

from agents.candidate_handoff import build_evaluation_request
from agents.candidate_validation import CandidateValidationError, validate_candidate
from agents.context import artifact_ref, load_design_context, optimization_target
from agents.evaluation_tools import CandidateToolAdapter
from agents.schemas import CandidateArtifact, EvaluationPolicy, EvaluationRequest
from rtlbaseline.config import load_design
from rtlbaseline.sv_bundle import bundle_guidance, materialize


@pytest.fixture
def case(tmp_path):
    base = tmp_path / "inputs"
    base.mkdir()
    files = {
        "dep.sv": "module dep; endmodule\n",
        "target.sv": "module target; endmodule\n",
        "wrapper.sv": "module dut; target u(); endmodule\n",
        "oracle.sv": "module oracle; dut d(); endmodule\n",
        "inc/h.svh": "// header\n",
        "spec.md": "Preserve the behavior.\n",
    }
    pins = {}
    for name, text in files.items():
        p = base / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        pins[name] = hashlib.sha256(p.read_bytes()).hexdigest()
    manifest = base / "design.toml"
    manifest.write_text(
        '[design]\nid="bundle"\nsource="test"\nsource_kind="open_source"\ntop_module="dut"\n'
        '[files]\nrtl=["dep.sv","target.sv","wrapper.sv"]\ntestbenches=["oracle.sv"]\nspecification="spec.md"\n'
        '[bundle]\neditable_rtl="target.sv"\ninclude_dirs=["inc"]\nclock_ports=["clk"]\n'
        "[bundle.input_sha256]\n"
        + "\n".join(f'{json.dumps(k)}="{v}"' for k, v in pins.items())
        + "\n"
    )
    report = tmp_path / "baseline.json"
    report.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "created_at_utc": "2026-12-19T00:00:00Z",
                "overall_status": "GENERIC_BASELINE_VALIDATED_PHYSICAL_PPA_PENDING",
                "design": {"id": "bundle", "top_module": "dut"},
                **dict.fromkeys(
                    (
                        "compilation",
                        "functional_validation",
                        "generic_synthesis",
                        "technology_mapping",
                        "formal_equivalence",
                        "physical_ppa",
                        "power",
                        "energy",
                        "reproducibility",
                    ),
                    {},
                ),
            }
        )
    )
    ctx = load_design_context(manifest, report)
    attempt = tmp_path / "0123456789ab"
    attempt.mkdir()
    candidate = attempt / "candidate.v"
    candidate.write_text("module target; wire x; endmodule\n")
    request = EvaluationRequest(
        evaluation_id="evaluation",
        campaign_id="trial",
        attempt_id=attempt.name,
        design_context=ctx,
        policy=EvaluationPolicy(),
        candidate=CandidateArtifact(
            candidate_id=attempt.name,
            design_id="bundle",
            top_module="dut",
            source_format="rtl_files",
            rtl_files=(artifact_ref(candidate),),
        ),
    )
    return ctx, attempt, candidate, request


def test_editable_scope_and_formal_inventory(case, monkeypatch):
    ctx, attempt, candidate, request = case
    result = validate_candidate(request, candidate_root=attempt)
    config = load_design(ctx.manifest.path)
    assert optimization_target(ctx).path == str(config.rtl_files[1])
    assert result.candidate_files == (candidate,)
    assert result.candidate_config.rtl_files == (
        config.rtl_files[0],
        candidate,
        config.rtl_files[2],
    )
    work, _ = materialize(result.candidate_config, attempt / "stage")
    assert (work / "target.sv").read_bytes() == candidate.read_bytes()
    assert (work / "wrapper.sv").read_bytes() == config.rtl_files[2].read_bytes()
    assert "oracle.sv" not in bundle_guidance(config)
    adapter = CandidateToolAdapter.from_request(request, candidate_root=attempt)

    def fake_formal(reference, *, candidate_files, **kwargs):
        assert reference.rtl_files == config.rtl_files
        assert candidate_files == result.candidate_config.rtl_files
        return {"status": "PASS"}

    monkeypatch.setattr("agents.evaluation_tools.check_equivalence", fake_formal)
    assert adapter.run_formal(log_dir=attempt / "formal")["status"] == "PASS"


def test_bundle_rejects_wrapper_or_extra_source(case):
    ctx, attempt, candidate, request = case
    candidate.write_text("module dut; endmodule\n")
    changed = request.candidate.model_copy(update={"rtl_files": (artifact_ref(candidate),)})
    with pytest.raises(CandidateValidationError, match="module set"):
        validate_candidate(
            request.model_copy(update={"candidate": changed}), candidate_root=attempt
        )
    extra = attempt / "extra.sv"
    extra.write_text("module target; endmodule\n")
    changed = changed.model_copy(
        update={"rtl_files": (artifact_ref(candidate), artifact_ref(extra))}
    )
    with pytest.raises(CandidateValidationError, match="exactly one"):
        validate_candidate(
            request.model_copy(update={"candidate": changed}), candidate_root=attempt
        )


def test_bundle_handoff_uses_editable_hash_and_top(case):
    ctx, attempt, candidate, _ = case
    target = optimization_target(ctx)
    proposal = {
        "candidate_id": attempt.name,
        "model": "fixture",
        "reference_module": ctx.top_module,
        "reference_rtl": target.path,
        "spec_path": ctx.specification.path,
        "baseline_report": ctx.baseline_report.path,
        "rtl_path": str(candidate),
        "hypothesis": "fixture",
        "parent_sha256": target.sha256,
        "spec_sha256": ctx.specification.sha256,
        "baseline_report_sha256": ctx.baseline_report.sha256,
        "candidate_sha256": artifact_ref(candidate).sha256,
        "finish_reason": "stop",
        "repair_count": 0,
        "preflight_status": "PASS",
        "preflight_error": None,
        "validation_errors": [],
        "status": "GENERATED_PREFLIGHT_PASSED",
    }
    path = attempt / "proposal.json"
    path.write_text(json.dumps(proposal))
    request, root = build_evaluation_request(
        path,
        context=ctx,
        policy=EvaluationPolicy(),
        campaign_id="trial",
        evaluation_id="evaluation",
    )
    assert root == attempt and request.candidate.rtl_files == (artifact_ref(candidate),)
    assert (
        validate_candidate(request, candidate_root=root).candidate_config.rtl_files[1] == candidate
    )


def test_bundle_header_change_rejected(case):
    ctx, attempt, _, request = case
    (Path(ctx.manifest.path).parent / "inc/h.svh").write_text("tampered")
    with pytest.raises(CandidateValidationError, match="SHA-256 mismatch"):
        validate_candidate(request, candidate_root=attempt)


def test_bridge_fails_closed_on_unproved_export(case, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from rtlbaseline.sv_bundle import export_orfs_verilog

    ctx, _, _, _ = case
    config = load_design(ctx.manifest.path)
    work = tmp_path / "bridge_work"
    work.mkdir()
    il = work / "elaborated.il"
    il.write_text("fixture")
    evidence = {
        "manifest_sha256": ctx.manifest.sha256,
        "staged_input_sha256": dict(config.bundle.pins),
    }
    monkeypatch.setattr(
        "rtlbaseline.sv_bundle.elaborate",
        lambda *args: (il, {"status": "PASS", "tool_version": "fixture-yosys", "bundle": evidence}),
    )

    def fake_run(command, **kwargs):
        if command[0] == "yosys":
            report = {"modules": {"dut": {"ports": {"x": {"direction": "input", "bits": [1]}}}}}
            for label in ("gold", "gate"):
                (work / f"bridge_{label}.json").write_text(json.dumps(report))
            (work / "bridge.v").write_text("module dut(input x); endmodule\n")
            return SimpleNamespace(status="PASS")
        return SimpleNamespace(status="FAIL")

    monkeypatch.setattr("rtlbaseline.sv_bundle.run_tool", fake_run)
    destination = tmp_path / "physical.v"
    with pytest.raises(ValueError, match="did not pass equivalence"):
        export_orfs_verilog(config, destination, tmp_path / "evidence")
    assert not destination.exists()


def test_bundle_rejects_directives_and_binding(case):
    from agents.candidate_validation import validate_bundle_candidate

    ctx, _, _, _ = case
    config = load_design(ctx.manifest.path)
    for text in (
        "`timescale 1ns/1ps\nmodule target; endmodule",
        "module target; bind dut target x(); endmodule",
    ):
        with pytest.raises(CandidateValidationError, match="directives or extra design units"):
            validate_bundle_candidate(config, text)
