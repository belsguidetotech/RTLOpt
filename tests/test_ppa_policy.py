import math

from agents.ppa_policy import feedback_strategy


def test_no_gain_prompts_new_structural_hypothesis_not_fake_measurements():
    guidance = feedback_strategy("NO_GAIN", {"final_stdcell_area_um2": 0.0})
    assert "NO_GAIN" not in guidance or "unchanged" in guidance
    assert "ONE different" in guidance
    assert "synthesis structure" in guidance
    assert "PPA_STRATEGY_V1" in guidance


def test_tradeoff_identifies_regressed_metrics():
    advice = feedback_strategy(
        "TRADEOFF",
        {
            "setup_wns_ns": -5.0,
            "final_stdcell_area_um2": 12.0,
        },
    )
    assert "setup timing" in advice
    assert "regress" in advice
    assert "never" in advice.lower()


def test_real_improvement_requires_further_measurement():
    advice = feedback_strategy("IMPROVEMENT", {"final_stdcell_area_um2": 3.0})
    assert "independently proven" in advice


def test_unproved_or_nonfinite_never_produces_strategy():
    for state in ("INELIGIBLE", "INCOMPLETE", "FAILED", "UNKNOWN"):
        assert feedback_strategy(state, {}) == ""
    assert feedback_strategy("TRADEOFF", {"setup_wns_ns": math.nan}) == ""
    assert feedback_strategy("IMPROVEMENT", {"setup_wns_ns": True}) == ""


def test_learner_integrates_policy_only_behind_existing_physical_gate():
    import ast
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "agents/learning_engine.py").read_text()
    tree = ast.parse(source)
    text = ast.unparse(tree)
    assert "classify_physical_evaluation(result)" in text
    assert "feedback_strategy(selection.status, selection.improvements_pct" in text
    assert "result.formal_equivalence.status == 'PROVED'" in text
    assert "result.stages['physical_ppa'].status == 'PASS'" in text
