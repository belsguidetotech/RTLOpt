`timescale 1ns/1ps
module verified_counter_12 (
  input  rst_n,
  input  clk,
  input  valid_count,
  output reg [3:0] out
);

  wire [3:0] next_val;
  wire       wrap;

  assign next_val = out + 4'd1;
  assign wrap = next_val[3] & next_val[2] & ~next_val[1] & ~next_val[0];

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n)
      out <= 4'b0000;
    else if (valid_count)
      out <= wrap ? 4'b0000 : next_val;
    else
      out <= out;
  end

endmodule
