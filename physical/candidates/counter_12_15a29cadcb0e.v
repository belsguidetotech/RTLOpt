`timescale 1ns/1ps
module verified_counter_12 
(
  input rst_n,
  input clk,
  input valid_count,

  output reg [3:0] out
);

  reg [3:0] next_out;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) 
      out <= 4'b0000;
    else
      out <= next_out;
  end

  always @(*) begin
    if (!rst_n)
      next_out = 4'b0000;
    else if (valid_count && (out == 4'd11))
      next_out = 4'b0000;
    else if (valid_count)
      next_out = out + 1;
    else
      next_out = out;
  end

endmodule
