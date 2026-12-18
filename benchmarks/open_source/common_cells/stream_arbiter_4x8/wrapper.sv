module stream_arbiter_4x8 (
 input logic clk_i, rst_ni, clr_i,
 input logic [3:0][7:0] inp_data_i,
 input logic [3:0] inp_valid_i,
 output logic [3:0] inp_ready_o,
 output logic [7:0] oup_data_o,
 output logic oup_valid_o,
 input logic oup_ready_i
);
 cc_stream_arbiter #(.data_t(logic [7:0]), .NumInp(4),
   .ArbMode(cc_pkg::ARB_RR)) dut (.*);
endmodule
