module barrel_shifter (in, ctrl, out);
  input  [7:0] in;
  input  [2:0] ctrl;
  output [7:0] out;
  wire [7:0] a, b;

  assign a   = ctrl[0] ? {1'b0, in[7:1]} : in;
  assign b   = ctrl[1] ? {2'b00, a[7:2]} : a;
  assign out = ctrl[2] ? {4'b0000, b[7:4]} : b;

endmodule

module mux2X1 (in0, in1, sel, out);
  input in0, in1;
  input sel;
  output out;
  assign out = (sel) ? in1 : in0;
endmodule
