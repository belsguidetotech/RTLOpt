`timescale 1ns/1ps
module verified_counter_12 (
  input  rst_n,
  input  clk,
  input  valid_count,
  output reg [3:0] out
);

  wire at_max = out[3] & ~out[2] & out[1] & out[0];

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n)
      out <= 4'b0000;
    else if (valid_count)
      out <= at_max ? 4'b0000 : out + 1'b1;
    else
      out <= out;
  end

endmodule
