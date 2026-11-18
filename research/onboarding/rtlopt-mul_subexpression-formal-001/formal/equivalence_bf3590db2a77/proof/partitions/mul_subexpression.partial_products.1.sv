module miter (
  input  [  7:0] \__pi_multiplicand ,
  input  [  7:0] \__pi_multiplier ,
  input  [  7:0] \__pi_partial_products[0] ,
`ifdef DIRECT_CROSS_POINTS
`else
`endif
  output [  7:0] \__po_partial_products[1]__gold ,
  output [  7:0] \__po_partial_products[2]__gold ,
  output [  7:0] \__po_partial_products[3]__gold ,
  output [  7:0] \__po_partial_products[4]__gold ,
  output [  7:0] \__po_partial_products[5]__gold ,
  output [  7:0] \__po_partial_products[6]__gold ,
  output [  7:0] \__po_partial_products[7]__gold ,
  output [ 15:0] \__po_product__gold ,
  output [  7:0] \__po_partial_products[1]__gate ,
  output [  7:0] \__po_partial_products[2]__gate ,
  output [  7:0] \__po_partial_products[3]__gate ,
  output [  7:0] \__po_partial_products[4]__gate ,
  output [  7:0] \__po_partial_products[5]__gate ,
  output [  7:0] \__po_partial_products[6]__gate ,
  output [  7:0] \__po_partial_products[7]__gate ,
  output [ 15:0] \__po_product__gate
);
  \gold.mul_subexpression.partial_products.1 gold (
    .\__pi_multiplicand (\__pi_multiplicand ),
    .\__pi_multiplier (\__pi_multiplier ),
    .\__pi_partial_products[0] (\__pi_partial_products[0] ),
`ifdef DIRECT_CROSS_POINTS
`else
`endif
    .\__po_partial_products[1] (\__po_partial_products[1]__gold ),
    .\__po_partial_products[2] (\__po_partial_products[2]__gold ),
    .\__po_partial_products[3] (\__po_partial_products[3]__gold ),
    .\__po_partial_products[4] (\__po_partial_products[4]__gold ),
    .\__po_partial_products[5] (\__po_partial_products[5]__gold ),
    .\__po_partial_products[6] (\__po_partial_products[6]__gold ),
    .\__po_partial_products[7] (\__po_partial_products[7]__gold ),
    .\__po_product (\__po_product__gold )
  );
  \gate.mul_subexpression.partial_products.1 gate (
    .\__pi_multiplicand (\__pi_multiplicand ),
    .\__pi_multiplier (\__pi_multiplier ),
    .\__pi_partial_products[0] (\__pi_partial_products[0] ),
`ifdef DIRECT_CROSS_POINTS
`else
`endif
    .\__po_partial_products[1] (\__po_partial_products[1]__gate ),
    .\__po_partial_products[2] (\__po_partial_products[2]__gate ),
    .\__po_partial_products[3] (\__po_partial_products[3]__gate ),
    .\__po_partial_products[4] (\__po_partial_products[4]__gate ),
    .\__po_partial_products[5] (\__po_partial_products[5]__gate ),
    .\__po_partial_products[6] (\__po_partial_products[6]__gate ),
    .\__po_partial_products[7] (\__po_partial_products[7]__gate ),
    .\__po_product (\__po_product__gate )
  );
`ifdef ASSUME_DEFINED_INPUTS
  miter_def_prop #(8, "assume") \__pi_multiplicand__assume (\__pi_multiplicand );
  miter_def_prop #(8, "assume") \__pi_multiplier__assume (\__pi_multiplier );
  miter_def_prop #(8, "assume") \__pi_partial_products[0]__assume (\__pi_partial_products[0] );
`endif
`ifndef DIRECT_CROSS_POINTS
`endif
`ifdef CHECK_MATCH_POINTS
`endif
`ifdef CHECK_OUTPUTS
  miter_cmp_prop #(8, "assert") \__po_partial_products[1]__assert (\__po_partial_products[1]__gold , \__po_partial_products[1]__gate );
  miter_cmp_prop #(8, "assert") \__po_partial_products[2]__assert (\__po_partial_products[2]__gold , \__po_partial_products[2]__gate );
  miter_cmp_prop #(8, "assert") \__po_partial_products[3]__assert (\__po_partial_products[3]__gold , \__po_partial_products[3]__gate );
  miter_cmp_prop #(8, "assert") \__po_partial_products[4]__assert (\__po_partial_products[4]__gold , \__po_partial_products[4]__gate );
  miter_cmp_prop #(8, "assert") \__po_partial_products[5]__assert (\__po_partial_products[5]__gold , \__po_partial_products[5]__gate );
  miter_cmp_prop #(8, "assert") \__po_partial_products[6]__assert (\__po_partial_products[6]__gold , \__po_partial_products[6]__gate );
  miter_cmp_prop #(8, "assert") \__po_partial_products[7]__assert (\__po_partial_products[7]__gold , \__po_partial_products[7]__gate );
  miter_cmp_prop #(16, "assert") \__po_product__assert (\__po_product__gold , \__po_product__gate );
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
  miter_def_prop #(8, "cover") \__po_partial_products[1]__gold_cover (\__po_partial_products[1]__gold );
  miter_def_prop #(8, "cover") \__po_partial_products[2]__gold_cover (\__po_partial_products[2]__gold );
  miter_def_prop #(8, "cover") \__po_partial_products[3]__gold_cover (\__po_partial_products[3]__gold );
  miter_def_prop #(8, "cover") \__po_partial_products[4]__gold_cover (\__po_partial_products[4]__gold );
  miter_def_prop #(8, "cover") \__po_partial_products[5]__gold_cover (\__po_partial_products[5]__gold );
  miter_def_prop #(8, "cover") \__po_partial_products[6]__gold_cover (\__po_partial_products[6]__gold );
  miter_def_prop #(8, "cover") \__po_partial_products[7]__gold_cover (\__po_partial_products[7]__gold );
  miter_def_prop #(16, "cover") \__po_product__gold_cover (\__po_product__gold );
`endif
`ifdef COVER_DEF_GATE_OUTPUTS
  miter_def_prop #(8, "cover") \__po_partial_products[1]__gate_cover (\__po_partial_products[1]__gate );
  miter_def_prop #(8, "cover") \__po_partial_products[2]__gate_cover (\__po_partial_products[2]__gate );
  miter_def_prop #(8, "cover") \__po_partial_products[3]__gate_cover (\__po_partial_products[3]__gate );
  miter_def_prop #(8, "cover") \__po_partial_products[4]__gate_cover (\__po_partial_products[4]__gate );
  miter_def_prop #(8, "cover") \__po_partial_products[5]__gate_cover (\__po_partial_products[5]__gate );
  miter_def_prop #(8, "cover") \__po_partial_products[6]__gate_cover (\__po_partial_products[6]__gate );
  miter_def_prop #(8, "cover") \__po_partial_products[7]__gate_cover (\__po_partial_products[7]__gate );
  miter_def_prop #(16, "cover") \__po_product__gate_cover (\__po_product__gate );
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
module \gold.mul_subexpression.partial_products.1 (
  input  [  7:0] \__pi_multiplicand ,
  input  [  7:0] \__pi_multiplier ,
  input  [  7:0] \__pi_partial_products[0] ,
  output [  7:0] \__po_partial_products[1] ,
  output [  7:0] \__po_partial_products[2] ,
  output [  7:0] \__po_partial_products[3] ,
  output [  7:0] \__po_partial_products[4] ,
  output [  7:0] \__po_partial_products[5] ,
  output [  7:0] \__po_partial_products[6] ,
  output [  7:0] \__po_partial_products[7] ,
  output [ 15:0] \__po_product
);
endmodule
module \gate.mul_subexpression.partial_products.1 (
  input  [  7:0] \__pi_multiplicand ,
  input  [  7:0] \__pi_multiplier ,
  input  [  7:0] \__pi_partial_products[0] ,
  output [  7:0] \__po_partial_products[1] ,
  output [  7:0] \__po_partial_products[2] ,
  output [  7:0] \__po_partial_products[3] ,
  output [  7:0] \__po_partial_products[4] ,
  output [  7:0] \__po_partial_products[5] ,
  output [  7:0] \__po_partial_products[6] ,
  output [  7:0] \__po_partial_products[7] ,
  output [ 15:0] \__po_product
);
endmodule
