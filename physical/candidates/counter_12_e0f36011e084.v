`timescale 1ns/1ps
module verified_counter_12 
(
  input rst_n,
  input clk,
  input valid_count,

  output reg [3:0] out
);

  wire c10;
  wire t1;
  wire t2;
  wire t3;

  assign c10 = out[1] & out[0];
  assign t1  = out[0];
  assign t2  = c10 & ~out[3];
  assign t3  = c10 & (out[2] | out[3]);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      out <= 4'b0000;
    end
    else begin
      if (valid_count) begin
        out[0] <= ~out[0];
      end
      if (valid_count & t1) begin
        out[1] <= ~out[1];
      end
      if (valid_count & t2) begin
        out[2] <= ~out[2];
      end
      if (valid_count & t3) begin
        out[3] <= ~out[3];
      end
    end
  end

endmodule
