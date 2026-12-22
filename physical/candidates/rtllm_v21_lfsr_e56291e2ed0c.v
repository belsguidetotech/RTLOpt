module LFSR (out, clk, rst);
  input clk, rst;
  output [3:0] out;

  reg [3:0] q;

  always @(posedge clk, posedge rst)
  begin
    if (rst)
    begin
      q[3] <= 1'b0;
      q[2] <= 1'b0;
      q[1] <= 1'b0;
      q[0] <= 1'b0;
    end
    else
    begin
      q[3] <= q[2];
      q[2] <= q[1];
      q[1] <= q[0];
      q[0] <= ~(q[3] ^ q[2]);
    end
  end

  assign out = q;
endmodule
