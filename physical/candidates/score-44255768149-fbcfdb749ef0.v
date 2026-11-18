`timescale 1ns/1ps
module verified_counter_12
(
  input rst_n,
  input clk,
  input valid_count,

  output reg [3:0] out
);

  wire [3:0] next_out;

  assign next_out = (out == 4'd11) ? 4'b0000 : (out + 1'b1);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      out <= 4'b0000;
    end else if (valid_count) begin
      out <= next_out;
    end else begin
      out <= out;
    end
  end

endmodule
