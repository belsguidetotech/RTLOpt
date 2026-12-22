module sub_64bit(
  input [63:0] A,
  input [63:0] B,
  output reg [63:0] result,
  output reg overflow
);

  reg [63:0] p;
  reg [63:0] g;
  reg [63:0] GG;
  reg [63:0] PP;
  reg [63:0] c;
  integer d;
  integer i;

  always @(*) begin
    // Per-bit propagate/generate with ~B folded in
    p = ~(A ^ B);
    g = A & ~B;

    GG = g;
    PP = p;
    // Fold carry-in (=1) into bit 0: g0' = g0 | p0 = A0 | ~B0
    GG[0] = A[0] | ~B[0];
    PP[0] = 1'b0;

    // Brent-Kung up-sweep
    for (d = 1; d < 64; d = d * 2) begin
      for (i = 2 * d - 1; i < 64; i = i + 2 * d) begin
        GG[i] = GG[i] | (PP[i] & GG[i - d]);
        PP[i] = PP[i] & PP[i - d];
      end
    end

    // Brent-Kung down-sweep
    for (d = 16; d >= 1; d = d / 2) begin
      for (i = 3 * d - 1; i < 64; i = i + 2 * d) begin
        GG[i] = GG[i] | (PP[i] & GG[i - d]);
        PP[i] = PP[i] & PP[i - d];
      end
    end

    // Carry into each bit
    c[0] = 1'b1;
    c[63:1] = GG[62:0];

    result = p ^ c;

    // Overflow expressed through result[63], as in the reference
    overflow = (A[63] ^ B[63]) & (result[63] ^ A[63]);
  end

endmodule
