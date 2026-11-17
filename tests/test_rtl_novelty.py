"""Conservative normalization only; novelty is NOT formal equivalence."""

import json
from pathlib import Path

from agents.rtl_novelty import cosmetic_fingerprint, find_cosmetic_duplicate


def test_decimal_and_binary_literal_and_single_bit_parentheses_collapse():
    a = "localparam [3:0] S=4'b0001; x=(data_in[7]) ? S: 4'b0000;"
    b = "localparam [3:0] S=4'd1; x=data_in[7] ? S: 4'd0;"
    assert cosmetic_fingerprint(a) == cosmetic_fingerprint(b)


def test_material_operator_changes_remain_distinct():
    a = "module x; assign y = a & b; endmodule"
    b = "module x; assign y = a | b; endmodule"
    assert cosmetic_fingerprint(a) != cosmetic_fingerprint(b)


def test_directives_affect_fingerprint():
    a = "// synthesis keep\nmodule fsm; endmodule"
    b = "module fsm; endmodule"
    assert cosmetic_fingerprint(a) != cosmetic_fingerprint(b)


def test_cross_campaign_cosmetic_duplicate_lookup(tmp_path: Path):
    prior = tmp_path / "a7d929d0b9e3"
    prior.mkdir()
    (prior / "proposal.json").write_text(json.dumps({"reference_module": "fsm"}))
    (prior / "candidate.v").write_text("module fsm; localparam [3:0] S=4'b0001; endmodule")
    current = tmp_path / "a31cdb86bcca"
    current.mkdir()
    (current / "candidate.v").write_text("module fsm; localparam [3:0] S=4'd1; endmodule")
    assert (
        find_cosmetic_duplicate(current / "candidate.v", output_dir=tmp_path, top_module="fsm")
        == prior.name
    )
    assert (
        find_cosmetic_duplicate(current / "candidate.v", output_dir=tmp_path, top_module="other")
        is None
    )


def test_signedness_matters():
    assert cosmetic_fingerprint("assign y=4'sd15 < 0;") != cosmetic_fingerprint(
        "assign y=4'd15 < 0;"
    )


def test_preserves_string_comment_like_text_and_macros():
    a = 'module x; initial $display("http://a"); endmodule'
    b = 'module x; initial $display("http://b"); endmodule'
    assert cosmetic_fingerprint(a) != cosmetic_fingerprint(b)
    c = "`define SHIFT 1\nmodule x; endmodule"
    d = "`define SHIFT 2\nmodule x; endmodule"
    assert cosmetic_fingerprint(c) != cosmetic_fingerprint(d)
