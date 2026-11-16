from pathlib import Path

import pytest

from research.diagnose_eqy_partition import (
    DiagnosticError,
    amend_eqy_config,
    matched_nets,
)

BASE = '[gold]\nread_verilog "a.v"\nprep -top adder\n\n[gate]\nread_verilog "b.v"\nprep -top adder\n\n[strategy induction]\nuse sat\ndepth 12\n'


def test_excludes_only_internal_and_preserves_strategy():
    s = amend_eqy_config(BASE, ["Add_0"])
    assert BASE.rstrip() in s
    assert "[match *]\ngold-nomatch Add_0\ngate-nomatch Add_0\n" in s
    assert "nodefault" not in s


def test_rejects_existing_match_rules_and_injection():
    with pytest.raises(DiagnosticError):
        amend_eqy_config(BASE + "\n[match *]\ngold-match *\n", ["Add_0"])
    with pytest.raises(DiagnosticError):
        amend_eqy_config(BASE, ["Add_0\nnodefault"])
    with pytest.raises(DiagnosticError):
        amend_eqy_config(BASE, [])
    with pytest.raises(DiagnosticError):
        amend_eqy_config(BASE, ["Add_0", "Add_0"])


def test_matched_signal_check(tmp_path: Path):
    (tmp_path / "matched.ids").write_text(
        "# [*] gold-match *\nadder reg_0 reg_0\nadder mux_0 mux_0\n"
    )
    nets = matched_nets(tmp_path)
    assert "reg_0" in nets
    assert "Add_0" not in nets
    with pytest.raises(DiagnosticError):
        (tmp_path / "matched.ids").write_text("malformed row\n")
        matched_nets(tmp_path)


def test_real_cli_produces_diagnostic_record_without_overwriting(monkeypatch, tmp_path, capsys):
    import json
    import sys

    from research import diagnose_eqy_partition as module

    previous = tmp_path / "original" / "proof"
    previous.mkdir(parents=True)
    (previous.parent / "comparison.eqy").write_text(BASE)
    onboarding = tmp_path / "onboarding.json"
    onboarding.write_text(json.dumps({"formal": {"eqy_output_directory": str(previous)}}))
    out = tmp_path / "new"

    def fake_execute(_config, proof, _output, _timeout):
        proof.mkdir(parents=True)
        (proof / "PASS").write_text("")
        (proof / "matched.ids").write_text("adder reg_0 reg_0\nadder mux_0 mux_0\n")
        return 0

    monkeypatch.setattr(module, "execute_eqy", fake_execute)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "diagnose_eqy_partition",
            "--onboarding",
            str(onboarding),
            "--output-dir",
            str(out),
            "--exclude-internal",
            "Add_0",
            "--observable",
            "reg_0",
            "--execute",
        ],
    )
    assert module.main() == 0
    rec = json.loads((out / "diagnostic.json").read_text())
    assert rec["status"] == "DIAGNOSTIC_PROVED"
    assert rec["observable_matched"] is True
    assert rec["excluded_removed"] is True
    assert (previous.parent / "comparison.eqy").read_text() == BASE
    with pytest.raises(DiagnosticError, match="refusing overwrite"):
        module.main()


def test_incomplete_proof_never_marked_proved(monkeypatch, tmp_path):
    import json
    import sys

    from research import diagnose_eqy_partition as module

    original = tmp_path / "original" / "proof"
    original.mkdir(parents=True)
    (original.parent / "comparison.eqy").write_text(BASE)
    onboard = tmp_path / "onboarding.json"
    onboard.write_text(json.dumps({"formal": {"eqy_output_directory": str(original)}}))

    def fake(_config, proof, _output, _timeout):
        proof.mkdir(parents=True)
        (proof / "PASS").write_text("")
        (proof / "matched.ids").write_text("adder Add_0 Add_0\n")
        return 0

    monkeypatch.setattr(module, "execute_eqy", fake)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "diagnose_eqy_partition",
            "--onboarding",
            str(onboard),
            "--output-dir",
            str(tmp_path / "new"),
            "--exclude-internal",
            "Add_0",
            "--observable",
            "reg_0",
            "--execute",
        ],
    )
    assert module.main() == 2
    rec = json.loads((tmp_path / "new" / "diagnostic.json").read_text())
    assert rec["status"] == "NOT_PROVEN_OR_INVALID_MATCH"


def test_prefix_family_exclusion():
    s = amend_eqy_config(BASE, ["partial_products*"])
    assert "gold-nomatch partial_products*" in s
    assert "gate-nomatch partial_products*" in s
    with pytest.raises(DiagnosticError):
        amend_eqy_config(BASE, ["partial_products[0]"])
