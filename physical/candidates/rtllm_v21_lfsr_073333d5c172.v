module LFSR (out, clk, rst);
  input clk, rst;
  output reg [3:0] out;

  always @(posedge clk, posedge rst)
  begin
    if (rst)
    begin
      out[3] <= 1'b0;
      out[2] <= 1'b0;
      out[1] <= 1'b0;
      out[0] <= 1'b0;
    end
    else
    begin
      out[3] <= out[2];
      out[2] <= out[1];
      out[1] <= out[0];
      out[0] <= ~(out[3] ^ out[2]);
    end
  end
endmodule
