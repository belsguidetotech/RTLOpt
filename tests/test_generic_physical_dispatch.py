"""Generic GitHub dispatch uses frozen inputs and one immutable run identity."""

from pathlib import Path
from types import SimpleNamespace

from agents.physical_automation import GENERIC_WORKFLOW_TITLE, PhysicalAutomation


def test_generic_dispatch_includes_every_reviewed_input(tmp_path: Path):
    obj = object.__new__(PhysicalAutomation)
    obj.generic = True
    obj.repo = tmp_path
    obj.manifest = tmp_path / "benchmarks/rtlopt/fsm/design.toml"
    obj.pins = tmp_path / "configs/toolchains/rtlopt_fsm_orfs.toml"
    obj.published_path = "physical/candidates/rtlopt_fsm_a1.v"
    obj.c = SimpleNamespace(
        workflow="rtlrecipe-candidate-ppa.yml",
        github_repo="test/repo",
        branch="test/rtlopt-fsm",
        testbench_top="rtlopt_fsm_tb",
        success_marker="RTLRECIPE_FSM_PASS",
    )
    calls = []

    def capture(args, **kwargs):
        calls.append(args)
        return "https://github.com/test/repo/actions/runs/314159"

    obj._cmd = capture
    obj._check_run = lambda run_id, sha: {"workflowName": GENERIC_WORKFLOW_TITLE}
    assert obj._dispatch("a" * 40) == 314159
    cmd = calls[0]
    for item in (
        "manifest=benchmarks/rtlopt/fsm/design.toml",
        "pins=configs/toolchains/rtlopt_fsm_orfs.toml",
        "testbench_top=rtlopt_fsm_tb",
        "success_marker=RTLRECIPE_FSM_PASS",
        "candidate_rtl=physical/candidates/rtlopt_fsm_a1.v",
    ):
        assert item in cmd
