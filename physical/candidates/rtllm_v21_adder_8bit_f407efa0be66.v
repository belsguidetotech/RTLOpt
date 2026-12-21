module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    // Per-bit propagate (XOR, shared with sum) and generate
    wire [7:0] p;
    wire [7:0] g;

    assign p = a ^ b;
    assign g = a & b;

    // ----------------------------------------------------------------
    // Lower block (bits 3:0) group propagate / generate, balanced trees
    // ----------------------------------------------------------------
    wire p10;
    wire p32;
    wire g10;
    wire g32;
    wire P_lo;
    wire G_lo;
    wire c4;

    assign p10  = p[1] & p[0];
    assign p32  = p[3] & p[2];
    assign g10  = g[1] | (p[1] & g[0]);
    assign g32  = g[3] | (p[3] & g[2]);
    assign P_lo = p32 & p10;
    assign G_lo = g32 | (p32 & g10);

    assign c4 = G_lo | (P_lo & cin);

    // ----------------------------------------------------------------
    // Upper block (bits 7:4) group propagate / generate, balanced trees
    // ----------------------------------------------------------------
    wire p54;
    wire p76;
    wire g54;
    wire g76;
    wire P_hi;
    wire G_hi;

    assign p54  = p[5] & p[4];
    assign p76  = p[7] & p[6];
    assign g54  = g[5] | (p[5] & g[4]);
    assign g76  = g[7] | (p[7] & g[6]);
    assign P_hi = p76 & p54;
    assign G_hi = g76 | (p76 & g54);

    assign cout = G_hi | (P_hi & c4);

    // ----------------------------------------------------------------
    // Local carries: short ripple inside each 4-bit block
    // ----------------------------------------------------------------
    wire [7:0] k;

    assign k[0] = cin;
    assign k[1] = g[0] | (p[0] & k[0]);
    assign k[2] = g[1] | (p[1] & k[1]);
    assign k[3] = g[2] | (p[2] & k[2]);

    assign k[4] = c4;
    assign k[5] = g[4] | (p[4] & k[4]);
    assign k[6] = g[5] | (p[5] & k[5]);
    assign k[7] = g[6] | (p[6] & k[6]);

    // Sum
    assign sum = p ^ k;

endmodule
