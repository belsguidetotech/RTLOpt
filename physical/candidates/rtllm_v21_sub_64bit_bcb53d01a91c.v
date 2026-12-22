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
  integer j;
  integer s;

  always @(*) begin
    // Per-bit propagate/generate with ~B folded in
    p = ~(A ^ B);
    g = A & ~B;

    GG = g;
    PP = p;
    // Fold carry-in (=1) into bit 0
    GG[0] = A[0] | ~B[0];
    PP[0] = 1'b0;

    // Brent-Kung up-sweep on lower half (bits 0..31)
    for (d = 1; d < 32; d = d * 2) begin
      for (i = 2 * d - 1; i < 32; i = i + 2 * d) begin
        GG[i] = GG[i] | (PP[i] & GG[i - d]);
        PP[i] = PP[i] & PP[i - d];
      end
    end

    // Brent-Kung down-sweep on lower half
    for (d = 8; d >= 1; d = d / 2) begin
      for (i = 3 * d - 1; i < 32; i = i + 2 * d) begin
        GG[i] = GG[i] | (PP[i] & GG[i - d]);
        PP[i] = PP[i] & PP[i - d];
      end
    end

    // Sklansky local prefixes over [i:32] for upper half
    for (s = 0; s < 5; s = s + 1) begin
      for (i = 32; i < 64; i = i + 1) begin
        if ((((i - 32) >> s) & 1) == 1) begin
          j = 32 + ((((i - 32) >> s) << s)) - 1;
          GG[i] = GG[i] | (PP[i] & GG[j]);
          PP[i] = PP[i] & PP[j];
        end
      end
    end

    // Merge with group [31:0] carry
    for (i = 32; i < 63; i = i + 1) begin
      GG[i] = GG[i] | (PP[i] & GG[31]);
    end

    // Carry into each bit
    c[0] = 1'b1;
    c[63:1] = GG[62:0];

    result = p ^ c;

    // Overflow expressed through result[63], as in the reference
    overflow = (A[63] ^ B[63]) & (result[63] ^ A[63]);
  end

endmodule
