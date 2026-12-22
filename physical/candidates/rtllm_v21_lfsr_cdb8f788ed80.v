module LFSR (out, clk, rst);
  input clk, rst;
  output [3:0] out;

  reg q0n;
  reg [3:1] q;

  always @(posedge clk, posedge rst)
  begin
    if (rst)
    begin
      q0n <= 1'b1;
      q   <= 3'b000;
    end
    else
    begin
      q0n <= q[3] ^ q[2];
      q   <= {q[2:1], ~q0n};
    end
  end

  assign out = {q, ~q0n};
endmodule
