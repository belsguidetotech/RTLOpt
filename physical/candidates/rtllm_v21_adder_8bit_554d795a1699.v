module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    // Shared per-bit propagate / generate
    wire [7:0] p;
    wire [7:0] g;

    assign p = a ^ b;
    assign g = a & b;

    // Lower block local ripple carries (feed sum[3:0] only)
    wire c1, c2, c3;

    assign c1 = g[0] | (p[0] & cin);
    assign c2 = g[1] | (p[1] & c1);
    assign c3 = g[2] | (p[2] & c2);

    // Lower block group generate / propagate
    wire G_lo, P_lo;

    assign G_lo = g[3]
                | (p[3] & g[2])
                | (p[3] & p[2] & g[1])
                | (p[3] & p[2] & p[1] & g[0]);
    assign P_lo = p[3] & p[2] & p[1] & p[0];

    // Block boundary carry via lookahead
    wire c4;

    assign c4 = G_lo | (P_lo & cin);

    // Upper block local ripple carries (feed sum[7:4] only)
    wire c5, c6, c7;

    assign c5 = g[4] | (p[4] & c4);
    assign c6 = g[5] | (p[5] & c5);
    assign c7 = g[6] | (p[6] & c6);

    // Upper block group generate / propagate
    wire G_hi, P_hi;

    assign G_hi = g[7]
                | (p[7] & g[6])
                | (p[7] & p[6] & g[5])
                | (p[7] & p[6] & p[5] & g[4]);
    assign P_hi = p[7] & p[6] & p[5] & p[4];

    // Sum bits
    assign sum[0] = p[0] ^ cin;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;
    assign sum[4] = p[4] ^ c4;
    assign sum[5] = p[5] ^ c5;
    assign sum[6] = p[6] ^ c6;
    assign sum[7] = p[7] ^ c7;

    // Carry-out via lookahead
    assign cout = G_hi | (P_hi & c4);

endmodule
