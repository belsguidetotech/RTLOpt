`timescale 1ns/1ps
module verified_counter_12 
(
  input rst_n,
  input clk,
  input valid_count,

  output reg [3:0] out
);

  reg [3:0] next_out;
  reg reset_en;

  // Priority-based control logic
  assign reset_en = (out == 4'd11);

  // Next state logic
  always @(*) begin
    if (!rst_n) begin
      next_out = 4'b0000;
    end else if (valid_count) begin
      next_out = reset_en ? 4'b0000 : out + 1;
    end else begin
      next_out = out;
    end
  end

  // Synchronous reset and update
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      out <= 4'b0000;
    end else begin
      out <= next_out;
    end
  end

endmodule
