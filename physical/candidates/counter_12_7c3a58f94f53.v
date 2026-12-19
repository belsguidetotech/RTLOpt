`timescale 1ns/1ps
module verified_counter_12 
(
  input rst_n,
  input clk,
  input valid_count,

  output reg [3:0] out
);

  reg [3:0] next_out;
  reg enable;

  // Derived enable signal: enable increment only when counter < 11 and valid_count is high
  assign enable = valid_count && (out < 4'd11);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      out <= 4'b0000;
    end else begin
      if (enable) begin
        out <= out + 1;
      end else if (valid_count && (out == 4'd11)) begin
        out <= 4'b0000;
      end else begin
        // No change when valid_count is low or counter is at 11 and valid_count is low
        out <= out;
      end
    end
  end

endmodule
