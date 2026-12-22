`timescale 1ns/1ps
module verified_counter_12 
(
  input rst_n,
  input clk,
  input valid_count,

  output reg [3:0] out
);

  wire en1;
  wire e10;
  wire en2;
  wire en3;

  assign en1 = valid_count & out[0];
  assign e10 = en1 & out[1];
  assign en2 = e10 & ~out[3];
  assign en3 = e10 & (out[2] | out[3]);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      out <= 4'b0000;
    end
    else begin
      if (valid_count) begin
        out[0] <= ~out[0];
      end
      if (en1) begin
        out[1] <= ~out[1];
      end
      if (en2) begin
        out[2] <= ~out[2];
      end
      if (en3) begin
        out[3] <= ~out[3];
      end
    end
  end

endmodule
