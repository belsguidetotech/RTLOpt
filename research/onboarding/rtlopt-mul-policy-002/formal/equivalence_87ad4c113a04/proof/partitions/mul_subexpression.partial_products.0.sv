module miter (
  input  [  7:0] \__pi_multiplicand ,
  input  [  7:0] \__pi_multiplier ,
`ifdef DIRECT_CROSS_POINTS
`else
`endif
  output [  7:0] \__po_partial_products[0]__gold ,
  output [  7:0] \__po_partial_products[0]__gate
);
  \gold.mul_subexpression.partial_products.0 gold (
    .\__pi_multiplicand (\__pi_multiplicand ),
    .\__pi_multiplier (\__pi_multiplier ),
`ifdef DIRECT_CROSS_POINTS
`else
`endif
    .\__po_partial_products[0] (\__po_partial_products[0]__gold )
  );
  \gate.mul_subexpression.partial_products.0 gate (
    .\__pi_multiplicand (\__pi_multiplicand ),
    .\__pi_multiplier (\__pi_multiplier ),
`ifdef DIRECT_CROSS_POINTS
`else
`endif
    .\__po_partial_products[0] (\__po_partial_products[0]__gate )
  );
`ifdef ASSUME_DEFINED_INPUTS
  miter_def_prop #(8, "assume") \__pi_multiplicand__assume (\__pi_multiplicand );
  miter_def_prop #(8, "assume") \__pi_multiplier__assume (\__pi_multiplier );
`endif
`ifndef DIRECT_CROSS_POINTS
`endif
`ifdef CHECK_MATCH_POINTS
`endif
`ifdef CHECK_OUTPUTS
  miter_cmp_prop #(8, "assert") \__po_partial_products[0]__assert (\__po_partial_products[0]__gold , \__po_partial_products[0]__gate );
`endif
`ifdef COVER_DEF_CROSS_POINTS
  `ifdef DIRECT_CROSS_POINTS
  `else
  `endif
`endif
`ifdef COVER_DEF_GOLD_MATCH_POINTS
`endif
`ifdef COVER_DEF_GATE_MATCH_POINTS
`endif
`ifdef COVER_DEF_GOLD_OUTPUTS
  miter_def_prop #(8, "cover") \__po_partial_products[0]__gold_cover (\__po_partial_products[0]__gold );
`endif
`ifdef COVER_DEF_GATE_OUTPUTS
  miter_def_prop #(8, "cover") \__po_partial_products[0]__gate_cover (\__po_partial_products[0]__gate );
`endif
endmodule
module miter_cmp_prop #(parameter WIDTH=1, parameter TYPE="assert") (input [WIDTH-1:0] in_gold, in_gate);
  reg okay;
  integer i;
  always @* begin
    okay = 1;
    for (i = 0; i < WIDTH; i = i+1)
      okay = okay && (in_gold[i] === 1'bx || in_gold[i] === in_gate[i]);
  end
  generate
    if (TYPE == "assert") always @* assert(okay);
    if (TYPE == "assume") always @* assume(okay);
    if (TYPE == "cover")  always @* cover(okay);
  endgenerate
endmodule
module miter_def_prop #(parameter WIDTH=1, parameter TYPE="assert") (input [WIDTH-1:0] in);
  wire okay = ^in !== 1'bx;
  generate
    if (TYPE == "assert") always @* assert(okay);
    if (TYPE == "assume") always @* assume(okay);
    if (TYPE == "cover")  always @* cover(okay);
  endgenerate
endmodule
module \gold.mul_subexpression.partial_products.0 (
  input  [  7:0] \__pi_multiplicand ,
  input  [  7:0] \__pi_multiplier ,
  output [  7:0] \__po_partial_products[0]
);
endmodule
module \gate.mul_subexpression.partial_products.0 (
  input  [  7:0] \__pi_multiplicand ,
  input  [  7:0] \__pi_multiplier ,
  output [  7:0] \__po_partial_products[0]
);
endmodule
