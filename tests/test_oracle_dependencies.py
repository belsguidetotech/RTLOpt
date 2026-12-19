"""Frozen testbench dependencies are independent of candidate working directory."""

import hashlib

import pytest

from rtlbaseline.oracle_dependencies import expand_oracle, read_pinned_dependencies


def test_expansion_is_pinned_and_originals_unchanged(tmp_path):
    bench = tmp_path / "benchmark"
    bench.mkdir()
    dep = bench / "decoder.sv"
    dep.write_text("module decoder; endmodule\n")
    oracle = bench / "oracle.sv"
    oracle.write_text('`include "decoder.sv"\nmodule oracle; decoder d(); endmodule\n')
    original = oracle.read_bytes()
    digest = hashlib.sha256(dep.read_bytes()).hexdigest()
    deps = read_pinned_dependencies(bench, {"decoder.sv": digest})
    candidate = tmp_path / "candidate"
    candidate.mkdir()
    (candidate / "decoder.sv").write_text("untrusted shadow")
    expanded = expand_oracle(bench, oracle, deps)
    assert "module decoder; endmodule" in expanded
    assert "untrusted shadow" not in expanded
    assert oracle.read_bytes() == original
    dep.write_text("changed")
    with pytest.raises(ValueError, match="SHA-256"):
        expand_oracle(bench, oracle, deps)


def test_unlisted_or_cyclic_include_rejected(tmp_path):
    oracle = tmp_path / "oracle.sv"
    oracle.write_text('`include "missing.sv"\n')
    with pytest.raises(ValueError, match="Undeclared"):
        expand_oracle(tmp_path, oracle, ())
    dep = tmp_path / "missing.sv"
    dep.write_text('`include "missing.sv"\n')
    deps = read_pinned_dependencies(
        tmp_path, {dep.name: hashlib.sha256(dep.read_bytes()).hexdigest()}
    )
    with pytest.raises(ValueError, match="cyclic"):
        expand_oracle(tmp_path, oracle, deps)
