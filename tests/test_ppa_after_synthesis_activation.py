"""Activation is syntax-valid and uses the existing gated physical sidecar."""

import json
import subprocess
from pathlib import Path

from scripts.physical import auto_local_ppa

ROOT = Path(__file__).resolve().parents[1]


def test_activation_script_is_valid_bash():
    script = ROOT / "scripts" / "physical" / "enable_ppa_after_synthesis.sh"
    subprocess.run(["bash", "-n", str(script)], check=True)


def test_physical_admission_includes_synthesis_and_correctness():
    assert set(auto_local_ppa.GATES) == {
        "compilation",
        "functional_simulation",
        "generic_synthesis",
    }


def test_plan_and_scheduler_template_are_present_and_consistent():
    config = ROOT / "configs" / "experiments" / "open_source_smoke_local_ppa.json"
    args = ROOT / "configs" / "experiments" / "mac_ppa_launchd.args.example"
    plan = json.loads(config.read_text(encoding="utf-8"))
    ids = set()
    for design in plan["designs"]:
        assert design["id"] not in ids
        ids.add(design["id"])
        for key in ("manifest", "physical_pins"):
            assert (ROOT / design[key]).is_file(), (design["id"], key)
        assert design["testbench_top"]
        assert design["success_marker"]
    contents = args.read_text(encoding="utf-8").splitlines()
    assert "--execute" in contents
    assert "--backend" in contents
    assert contents[contents.index("--backend") + 1] == "docker"
    assert "--ssh-host" in contents
    assert "--remote-results" in contents
    assert "--watch-seconds" not in contents
