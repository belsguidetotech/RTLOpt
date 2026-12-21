module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Generate and propagate signals for each bit
    wire [7:0] g, p;
    assign g = a & b;
    assign p = a ^ b;

    // Internal carry signals - extended to 9 bits (carry[0] to carry[8])
    wire [8:0] carry;

    // CLA block for bits [3:0]
    // c0 = cin
    // c1 = g0 | (p0 & c0)
    // c2 = g1 | (p1 & g0) | (p1 & p0 & c0)
    // c3 = g2 | (p2 & g1) | (p2 & p1 & g0) | (p2 & p1 & p0 & c0)
    // c4 = g3 | (p3 & g2) | (p3 & p2 & g1) | (p3 & p2 & p1 & g0) | (p3 & p2 & p1 & p0 & c0)

    assign carry[0] = cin;
    assign carry[1] = g[0] | (p[0] & carry[0]);
    assign carry[2] = g[1] | (p[1] & g[0]) | (p[1] & p[0] & carry[0]);
    assign carry[3] = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & carry[0]);
    assign carry[4] = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & carry[0]);

    // CLA block for bits [7:4]
    // c5 = g4 | (p4 & c4)
    // c6 = g5 | (p5 & g4) | (p5 & p4 & c4)
    // c7 = g6 | (p6 & g5) | (p6 & p5 & g4) | (p6 & p5 & p4 & c4)
    // c8 = cout = g7 | (p7 & g6) | (p7 & p6 & g5) | (p7 & p6 & p5 & g4) | (p7 & p6 & p5 & p4 & c4)

    assign carry[5] = g[4] | (p[4] & carry[4]);
    assign carry[6] = g[5] | (p[5] & g[4]) | (p[5] & p[4] & carry[4]);
    assign carry[7] = g[6] | (p[6] & g[5]) | (p[6] & p[5] & g[4]) | (p[6] & p[5] & p[4] & carry[4]);
    assign carry[8] = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5]) | (p[7] & p[6] & p[5] & g[4]) | (p[7] & p[6] & p[5] & p[4] & carry[4]);

    // Compute sum bits using propagate signals and carry-in
    assign sum[0] = p[0] ^ carry[0];
    assign sum[1] = p[1] ^ carry[1];
    assign sum[2] = p[2] ^ carry[2];
    assign sum[3] = p[3] ^ carry[3];
    assign sum[4] = p[4] ^ carry[4];
    assign sum[5] = p[5] ^ carry[5];
    assign sum[6] = p[6] ^ carry[6];
    assign sum[7] = p[7] ^ carry[7];

    assign cout = carry[8];

endmodule
