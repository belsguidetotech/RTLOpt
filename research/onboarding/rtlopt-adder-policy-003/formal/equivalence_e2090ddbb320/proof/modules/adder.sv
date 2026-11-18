module miter (
  input  [ 31:0] \__pi_DATA_1 ,
  input  [ 31:0] \__pi_DATA_2 ,
  input  [  0:0] \__pi_SEL_0 ,
  input  [  0:0] \__pi_SEL_1 ,
  input  [  0:0] \__pi_clk ,
`ifdef DIRECT_CROSS_POINTS
`else
`endif
  output [ 31:0] \__mp_Add_0__gold ,
  output [ 31:0] \__mp_mux_0__gold ,
  output [ 31:0] \__mp_mux_1__gold ,
  output [ 31:0] \__mp_Add_0__gate ,
  output [ 31:0] \__mp_mux_0__gate ,
  output [ 31:0] \__mp_mux_1__gate ,
  output [ 31:0] \__po_reg_0__gold ,
  output [ 31:0] \__po_reg_0__gate
);
  \gold.adder gold (
    .\__pi_DATA_1 (\__pi_DATA_1 ),
    .\__pi_DATA_2 (\__pi_DATA_2 ),
    .\__pi_SEL_0 (\__pi_SEL_0 ),
    .\__pi_SEL_1 (\__pi_SEL_1 ),
    .\__pi_clk (\__pi_clk ),
`ifdef DIRECT_CROSS_POINTS
`else
`endif
    .\__mp_Add_0 (\__mp_Add_0__gold ),
    .\__mp_mux_0 (\__mp_mux_0__gold ),
    .\__mp_mux_1 (\__mp_mux_1__gold ),
    .\__po_reg_0 (\__po_reg_0__gold )
  );
  \gate.adder gate (
    .\__pi_DATA_1 (\__pi_DATA_1 ),
    .\__pi_DATA_2 (\__pi_DATA_2 ),
    .\__pi_SEL_0 (\__pi_SEL_0 ),
    .\__pi_SEL_1 (\__pi_SEL_1 ),
    .\__pi_clk (\__pi_clk ),
`ifdef DIRECT_CROSS_POINTS
`else
`endif
    .\__mp_Add_0 (\__mp_Add_0__gate ),
    .\__mp_mux_0 (\__mp_mux_0__gate ),
    .\__mp_mux_1 (\__mp_mux_1__gate ),
    .\__po_reg_0 (\__po_reg_0__gate )
  );
`ifdef ASSUME_DEFINED_INPUTS
  miter_def_prop #(32, "assume") \__pi_DATA_1__assume (\__pi_DATA_1 );
  miter_def_prop #(32, "assume") \__pi_DATA_2__assume (\__pi_DATA_2 );
  miter_def_prop #(1, "assume") \__pi_SEL_0__assume (\__pi_SEL_0 );
  miter_def_prop #(1, "assume") \__pi_SEL_1__assume (\__pi_SEL_1 );
  miter_def_prop #(1, "assume") \__pi_clk__assume (\__pi_clk );
`endif
`ifndef DIRECT_CROSS_POINTS
`endif
`ifdef CHECK_MATCH_POINTS
  miter_cmp_prop #(32, "assert") \__mp_Add_0__assert (\__mp_Add_0__gold , \__mp_Add_0__gate );
  miter_cmp_prop #(32, "assert") \__mp_mux_0__assert (\__mp_mux_0__gold , \__mp_mux_0__gate );
  miter_cmp_prop #(32, "assert") \__mp_mux_1__assert (\__mp_mux_1__gold , \__mp_mux_1__gate );
`endif
`ifdef CHECK_OUTPUTS
  miter_cmp_prop #(32, "assert") \__po_reg_0__assert (\__po_reg_0__gold , \__po_reg_0__gate );
`endif
`ifdef COVER_DEF_CROSS_POINTS
  `ifdef DIRECT_CROSS_POINTS
  `else
  `endif
`endif
`ifdef COVER_DEF_GOLD_MATCH_POINTS
  miter_def_prop #(32, "cover") \__mp_Add_0__gold_cover (\__mp_Add_0__gold );
  miter_def_prop #(32, "cover") \__mp_mux_0__gold_cover (\__mp_mux_0__gold );
  miter_def_prop #(32, "cover") \__mp_mux_1__gold_cover (\__mp_mux_1__gold );
`endif
`ifdef COVER_DEF_GATE_MATCH_POINTS
  miter_def_prop #(32, "cover") \__mp_Add_0__gate_cover (\__mp_Add_0__gate );
  miter_def_prop #(32, "cover") \__mp_mux_0__gate_cover (\__mp_mux_0__gate );
  miter_def_prop #(32, "cover") \__mp_mux_1__gate_cover (\__mp_mux_1__gate );
`endif
`ifdef COVER_DEF_GOLD_OUTPUTS
  miter_def_prop #(32, "cover") \__po_reg_0__gold_cover (\__po_reg_0__gold );
`endif
`ifdef COVER_DEF_GATE_OUTPUTS
  miter_def_prop #(32, "cover") \__po_reg_0__gate_cover (\__po_reg_0__gate );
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
module \gold.adder (
  input  [ 31:0] \__pi_DATA_1 ,
  input  [ 31:0] \__pi_DATA_2 ,
  input  [  0:0] \__pi_SEL_0 ,
  input  [  0:0] \__pi_SEL_1 ,
  input  [  0:0] \__pi_clk ,
  output [ 31:0] \__mp_Add_0 ,
  output [ 31:0] \__mp_mux_0 ,
  output [ 31:0] \__mp_mux_1 ,
  output [ 31:0] \__po_reg_0
);
endmodule
module \gate.adder (
  input  [ 31:0] \__pi_DATA_1 ,
  input  [ 31:0] \__pi_DATA_2 ,
  input  [  0:0] \__pi_SEL_0 ,
  input  [  0:0] \__pi_SEL_1 ,
  input  [  0:0] \__pi_clk ,
  output [ 31:0] \__mp_Add_0 ,
  output [ 31:0] \__mp_mux_0 ,
  output [ 31:0] \__mp_mux_1 ,
  output [ 31:0] \__po_reg_0
);
endmodule
