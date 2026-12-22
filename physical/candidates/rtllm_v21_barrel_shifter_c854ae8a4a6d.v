module barrel_shifter (in, ctrl, out);
  input  [7:0] in;
  input  [2:0] ctrl;
  output [7:0] out;
  reg    [7:0] t;

  always @* begin
    case (ctrl[1:0])
      2'd0:    t = in;
      2'd1:    t = {1'b0, in[7:1]};
      2'd2:    t = {2'b00, in[7:2]};
      default: t = {3'b000, in[7:3]};
    endcase
  end

  assign out[7:4] = t[7:4] & {4{~ctrl[2]}};
  assign out[3:0] = ctrl[2] ? t[7:4] : t[3:0];

endmodule

module mux2X1 (in0, in1, sel, out);
  input in0, in1;
  input sel;
  output out;
  assign out = (sel) ? in1 : in0;
endmodule
