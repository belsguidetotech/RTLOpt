"""Exercise all three branches of the DAC D reconciliation shell step."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/dac-exp-d-sequential.yml"
DESIGNS = ("counter_12", "rtlopt_mac", "rtlopt_alu64", "rtlopt_fsm")


def _reconcile_script() -> str:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["reconcile"]["steps"]
    selected = [
        step["run"]
        for step in steps
        if step.get("name") == "Gather sequential results and reconcile all four when complete"
    ]
    assert len(selected) == 1
    return selected[0]


def _execute(tmp_path: Path, *, count: int, canary: bool) -> subprocess.CompletedProcess[str]:
    script = _reconcile_script()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    uv = bin_dir / "uv"
    uv.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "assert args[:5] == ['run', '--no-sync', 'python', '-m', "
        "'research.generalization_evidence']\n"
        "p = Path(args[args.index('--output-dir') + 1])\n"
        "p.mkdir(parents=True, exist_ok=False)\n"
        "(p / 'reconciliation.marker').write_text('RECONCILED', encoding='utf-8')\n",
        encoding="utf-8",
    )
    uv.chmod(0o755)

    downloads = tmp_path / ".dac-exp-d" / "downloads"
    for name in DESIGNS[:count]:
        directory = downloads / f"dac-exp-d-sequential-rehearsal-{name}" / "results"
        directory.mkdir(parents=True)
    env = {
        **os.environ,
        "MODE": "rehearsal",
        "CANARY_ONLY": "true" if canary else "false",
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
    }
    return subprocess.run(
        ["bash", "-c", script],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("count", "canary", "expected"),
    [
        (4, False, "reconciliation.marker"),
        (4, True, "canary_status.json"),
        (0, True, "canary_status.json"),
        (3, False, "partial_status.json"),
    ],
)
def test_reconcile_workflow_does_not_precreate_strict_output(
    tmp_path: Path, count: int, canary: bool, expected: str
) -> None:
    completed = _execute(tmp_path, count=count, canary=canary)
    assert completed.returncode == 0, completed.stderr
    result = tmp_path / ".dac-exp-d" / "reconciled" / expected
    assert result.is_file()
    if expected.endswith(".json"):
        status = json.loads(result.read_text(encoding="utf-8"))
        assert status["design_artifacts"] == count
    else:
        assert result.read_text(encoding="utf-8") == "RECONCILED"
