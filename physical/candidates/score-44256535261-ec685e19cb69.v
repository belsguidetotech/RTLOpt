`timescale 1ns/1ps
module verified_counter_12 (
  input  rst_n,
  input  clk,
  input  valid_count,
  output reg [3:0] out
);

  reg tc;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      out <= 4'b0000;
      tc  <= 1'b0;
    end else if (valid_count) begin
      if (tc) begin
        out <= 4'b0000;
        tc  <= 1'b0;
      end else begin
        out <= out + 1;
        tc  <= (out == 4'd10);
      end
    end
  end

endmodule
