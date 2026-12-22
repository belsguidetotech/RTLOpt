`timescale 1ns/1ps
module verified_counter_12 
(
  input rst_n,
  input clk,
  input valid_count,

  output reg [3:0] out
);

  wire [3:0] nxt;
  wire c10;

  assign c10 = out[1] & out[0];

  assign nxt[0] = ~out[0];
  assign nxt[1] = out[1] ^ out[0];
  assign nxt[2] = ~out[3] & (out[2] ^ c10);
  assign nxt[3] = (out[2] & c10) | (out[3] & ~c10);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      out <= 4'b0000;
    end
    else if (valid_count) begin
      out <= nxt;
    end
  end

endmodule
