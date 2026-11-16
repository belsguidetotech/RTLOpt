import ast
from pathlib import Path

from agents.ppa_prompts import (
    PPA_HYPOTHESIS_REQUIREMENTS,
    PPA_IMPLEMENTATION_REQUIREMENTS,
)


def test_hypothesis_prompt_protects_frozen_oracle_and_targets_hardware():
    for required in ("structural", "synthesis-level", "NO_GAIN", "TRADEOFF", "expert"):
        assert required in PPA_HYPOTHESIS_REQUIREMENTS
    assert "top-level ports" in PPA_IMPLEMENTATION_REQUIREMENTS
    assert "formal equivalence" in PPA_IMPLEMENTATION_REQUIREMENTS


def test_designer_source_uses_fixed_prompts_in_both_stages():
    source = Path(__file__).resolve().parents[1] / "agents/designer.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    stage = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_generate_design"
    ]
    assert len(stage) == 1
    text = ast.unparse(stage[0])
    assert "PPA_HYPOTHESIS_REQUIREMENTS" in text
    assert "PPA_IMPLEMENTATION_REQUIREMENTS" in text
    assert "learner_feedback" in text


def test_designer_builds_ppa_grounded_inference_prompts_without_llm():
    # Extract the real Designer method without importing Academy or launching a model.
    source = (Path(__file__).resolve().parents[1] / "agents/designer.py").read_text()
    module = ast.parse(source)
    cls = next(n for n in module.body if isinstance(n, ast.ClassDef) and n.name == "DesignerAgent")
    method = next(
        n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "_generate_design"
    )
    standalone = ast.Module(
        body=[
            ast.ClassDef(name="PromptStub", bases=[], keywords=[], body=[method], decorator_list=[])
        ],
        type_ignores=[],
    )
    ast.fix_missing_locations(standalone)
    import json

    ns = {
        "json": json,
        "PPA_HYPOTHESIS_REQUIREMENTS": PPA_HYPOTHESIS_REQUIREMENTS,
        "PPA_IMPLEMENTATION_REQUIREMENTS": PPA_IMPLEMENTATION_REQUIREMENTS,
    }
    exec(compile(standalone, "designer_method_test", "exec"), ns)
    stub = ns["PromptStub"]()
    stub.hypothesis_max_tokens = 2048
    stub.max_tokens = 4096
    prompts = []

    def fake_chat(*, system_prompt, user_prompt, max_tokens):
        prompts.append(user_prompt)
        if len(prompts) == 1:
            return "Restructure FSM state decoding while preserving latency", "stop"
        return "module fsm(input clk, output done); assign done = 1'b0; endmodule", "stop"

    stub._chat = fake_chat
    hypothesis, candidate, finish = stub._generate_design(
        "module fsm(input clk, output done); assign done = 1'b0; endmodule",
        "Preserve behavior",
        {"area_um2": 100},
        "fsm",
        learner_feedback="PPA_STRATEGY_V1: netlist did not change",
    )
    assert len(prompts) == 2
    assert "PPA_STRATEGY_V1" in prompts[0] and "PPA_STRATEGY_V1" in prompts[1]
    assert "synthesis-level" in prompts[0]
    assert "Implementation integrity:" in prompts[1]
    assert hypothesis.startswith("Restructure") and candidate.startswith("module")
    assert finish == "stop"
