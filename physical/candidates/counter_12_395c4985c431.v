`timescale 1ns/1ps
module verified_counter_12
(
  input rst_n,
  input clk,
  input valid_count,

  output reg [3:0] out
);

  wire at_max;
  wire [3:0] next_count;

  assign at_max = out[3] & ~out[2] & out[1] & out[0];

  assign next_count = at_max ? 4'b0000 : (out + 1'b1);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      out <= 4'b0000;
    end else if (valid_count) begin
      out <= next_count;
    end
  end

endmodule
