"""Fail-closed tests for mapped-netlist import compatibility."""

from pathlib import Path

import pytest

from scripts.physical.normalize_mapped_netlist import normalize


def test_signed_declarations_only(tmp_path: Path) -> None:
    path = tmp_path / "1_2_yosys.v"
    path.write_text(
        "module mac(clk, a, z);\n"
        "  input clk;\n"
        "  input signed [7:0] a;\n"
        "  wire signed [7:0] a;\n"
        "  output signed [15:0] z;\n"
        "  wire signed [15:0] z;\n"
        "  sky130_fd_sc_hd__buf_1 cell (.A(a[0]), .X(z[0]));\n"
        "endmodule\n"
    )
    assert normalize(path) == 4
    assert normalize(path) == 0
    assert "signed" not in path.read_text()
    assert "sky130_fd_sc_hd__buf_1 cell" in path.read_text()


@pytest.mark.parametrize(
    "unsafe",
    [
        "module mac(input a);\n  assign y = a;\nendmodule\n",
        "module mac(input a);\n  always @(*) y = a;\nendmodule\n",
        "module mac(input a);\n  wire signed [7:0] a, b;\nendmodule\n",
    ],
)
def test_reject_nonstructural_or_unexpected_syntax(tmp_path: Path, unsafe: str) -> None:
    path = tmp_path / "1_2_yosys.v"
    path.write_text(unsafe)
    with pytest.raises(ValueError):
        normalize(path)
    assert path.read_text() == unsafe
