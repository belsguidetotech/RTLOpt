"""D dispatch is isolated from A and defaults to local-only rehearsal."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_exp_d_matrix_and_no_spend_default():
    source = (ROOT / ".github/workflows/dac-exp-d.yml").read_text()
    workflow = yaml.safe_load(source)
    dispatch = workflow.get("on", workflow.get(True))["workflow_dispatch"]["inputs"]
    assert dispatch["execute"]["default"] is False
    assert workflow["jobs"]["design"]["strategy"]["matrix"]["design"] == [
        "counter_12",
        "rtlopt_mac",
        "rtlopt_alu64",
        "rtlopt_fsm",
    ]
    assert "counter12_pilot" not in source
    assert "--select-design" in source
    assert "--resume" in source
    assert "--module" not in source
    assert "if: inputs.execute" in source
    assert "refusing fresh paid calls" in source
    assert "include-hidden-files: true" in source
    assert "research.generalization_evidence" in source


def test_rehearsal_module_has_no_live_dispatch_adapter():
    source = (ROOT / "research/exp_d_rehearsal.py").read_text()
    assert "LiveOperations" not in source
    assert "OpenAICompatibleChat" not in source
    assert "PhysicalAutomation" not in source
