"""Deterministic bundle validation tests (no external tools required)."""

import hashlib
from dataclasses import replace

import pytest

from rtlbaseline.config import load_design
from rtlbaseline.sv_bundle import materialize, simulation_command, slang_command


@pytest.fixture
def design(tmp_path):
    base = tmp_path / "design"
    base.mkdir()
    entries = {
        "dep.sv": "module dep; endmodule\n",
        "dut.sv": "module dut; endmodule\n",
        "tb.sv": "module tb; endmodule\n",
        "inc/header.svh": "// pinned\n",
    }
    pins = []
    for name, content in entries.items():
        p = base / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        pins.append(f'"{name}" = "{hashlib.sha256(p.read_bytes()).hexdigest()}"')
    p = base / "design.toml"
    p.write_text(
        '[design]\nid="test"\nsource="test"\nsource_kind="open_source"\ntop_module="dut"\n'
        '[files]\nrtl=["dep.sv","dut.sv"]\ntestbenches=["tb.sv"]\n'
        '[bundle]\neditable_rtl="dut.sv"\ninclude_dirs=["inc"]\nsim_parameters={N=2}\n'
        "[bundle.input_sha256]\n" + "\n".join(pins) + "\n"
    )
    return load_design(p)


def test_bundle_stages_only_pinned_files(design, tmp_path, monkeypatch):
    monkeypatch.delenv("RTLOPT_VERILATOR_CXX", raising=False)
    (design.manifest_path.parent / "inc/unpinned.svh").write_text("ignore")
    work, evidence = materialize(design, tmp_path / "out")
    assert not (work / "inc/unpinned.svh").exists()
    assert evidence["frozen_input_sha256"] == evidence["staged_input_sha256"]
    assert slang_command(design).endswith("-Iinc dep.sv dut.sv")
    command = simulation_command(design, "tb")
    assert "--assert" in command and "-GN=2" in command


def test_bundle_rejects_changed_header(design, tmp_path):
    (design.manifest_path.parent / "inc/header.svh").write_text("tampered")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        materialize(design, tmp_path / "out")


def test_bundle_only_editable_source_changes(design, tmp_path):
    edit = tmp_path / "candidate.sv"
    edit.write_text("module dut; wire x; endmodule\n")
    work, evidence = materialize(
        replace(design, rtl_files=(design.rtl_files[0], edit)), tmp_path / "out"
    )
    assert (work / "dut.sv").read_bytes() == edit.read_bytes()
    assert evidence["frozen_input_sha256"]["dut.sv"] != evidence["staged_input_sha256"]["dut.sv"]
    with pytest.raises(ValueError, match="Read-only dependency"):
        materialize(replace(design, rtl_files=(edit, design.rtl_files[1])), tmp_path / "out")
