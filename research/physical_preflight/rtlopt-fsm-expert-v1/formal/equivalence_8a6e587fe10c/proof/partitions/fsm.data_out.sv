module miter (
  input  [  0:0] \__pi_clk ,
  input  [  7:0] \__pi_data_in ,
  input  [  0:0] \__pi_rst_n ,
  input  [  0:0] \__pi_start ,
`ifdef DIRECT_CROSS_POINTS
`else
`endif
  output [  7:0] \__po_data_out__gold ,
  output [  0:0] \__po_done__gold ,
  output [  3:0] \__po_next_state__3_0__gold ,
  output [  3:0] \__po_state__3_0__gold ,
  output [  7:0] \__po_data_out__gate ,
  output [  0:0] \__po_done__gate ,
  output [  3:0] \__po_next_state__3_0__gate ,
  output [  3:0] \__po_state__3_0__gate
);
  \gold.fsm.data_out gold (
    .\__pi_clk (\__pi_clk ),
    .\__pi_data_in (\__pi_data_in ),
    .\__pi_rst_n (\__pi_rst_n ),
    .\__pi_start (\__pi_start ),
`ifdef DIRECT_CROSS_POINTS
`else
`endif
    .\__po_data_out (\__po_data_out__gold ),
    .\__po_done (\__po_done__gold ),
    .\__po_next_state__3_0 (\__po_next_state__3_0__gold ),
    .\__po_state__3_0 (\__po_state__3_0__gold )
  );
  \gate.fsm.data_out gate (
    .\__pi_clk (\__pi_clk ),
    .\__pi_data_in (\__pi_data_in ),
    .\__pi_rst_n (\__pi_rst_n ),
    .\__pi_start (\__pi_start ),
`ifdef DIRECT_CROSS_POINTS
`else
`endif
    .\__po_data_out (\__po_data_out__gate ),
    .\__po_done (\__po_done__gate ),
    .\__po_next_state__3_0 (\__po_next_state__3_0__gate ),
    .\__po_state__3_0 (\__po_state__3_0__gate )
  );
`ifdef ASSUME_DEFINED_INPUTS
  miter_def_prop #(1, "assume") \__pi_clk__assume (\__pi_clk );
  miter_def_prop #(8, "assume") \__pi_data_in__assume (\__pi_data_in );
  miter_def_prop #(1, "assume") \__pi_rst_n__assume (\__pi_rst_n );
  miter_def_prop #(1, "assume") \__pi_start__assume (\__pi_start );
`endif
`ifndef DIRECT_CROSS_POINTS
`endif
`ifdef CHECK_MATCH_POINTS
`endif
`ifdef CHECK_OUTPUTS
  miter_cmp_prop #(8, "assert") \__po_data_out__assert (\__po_data_out__gold , \__po_data_out__gate );
  miter_cmp_prop #(1, "assert") \__po_done__assert (\__po_done__gold , \__po_done__gate );
  miter_cmp_prop #(4, "assert") \__po_next_state__3_0__assert (\__po_next_state__3_0__gold , \__po_next_state__3_0__gate );
  miter_cmp_prop #(4, "assert") \__po_state__3_0__assert (\__po_state__3_0__gold , \__po_state__3_0__gate );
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
  miter_def_prop #(8, "cover") \__po_data_out__gold_cover (\__po_data_out__gold );
  miter_def_prop #(1, "cover") \__po_done__gold_cover (\__po_done__gold );
  miter_def_prop #(4, "cover") \__po_next_state__3_0__gold_cover (\__po_next_state__3_0__gold );
  miter_def_prop #(4, "cover") \__po_state__3_0__gold_cover (\__po_state__3_0__gold );
`endif
`ifdef COVER_DEF_GATE_OUTPUTS
  miter_def_prop #(8, "cover") \__po_data_out__gate_cover (\__po_data_out__gate );
  miter_def_prop #(1, "cover") \__po_done__gate_cover (\__po_done__gate );
  miter_def_prop #(4, "cover") \__po_next_state__3_0__gate_cover (\__po_next_state__3_0__gate );
  miter_def_prop #(4, "cover") \__po_state__3_0__gate_cover (\__po_state__3_0__gate );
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
module \gold.fsm.data_out (
  input  [  0:0] \__pi_clk ,
  input  [  7:0] \__pi_data_in ,
  input  [  0:0] \__pi_rst_n ,
  input  [  0:0] \__pi_start ,
  output [  7:0] \__po_data_out ,
  output [  0:0] \__po_done ,
  output [  3:0] \__po_next_state__3_0 ,
  output [  3:0] \__po_state__3_0
);
endmodule
module \gate.fsm.data_out (
  input  [  0:0] \__pi_clk ,
  input  [  7:0] \__pi_data_in ,
  input  [  0:0] \__pi_rst_n ,
  input  [  0:0] \__pi_start ,
  output [  7:0] \__po_data_out ,
  output [  0:0] \__po_done ,
  output [  3:0] \__po_next_state__3_0 ,
  output [  3:0] \__po_state__3_0
);
endmodule
