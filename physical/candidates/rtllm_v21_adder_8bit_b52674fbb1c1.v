module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Generate and propagate signals for each bit
    wire [7:0] g, p;
    assign g = a & b;
    assign p = a ^ b;

    // Compute carries using carry-lookahead logic
    wire c0, c1, c2, c3, c4, c5, c6, c7, c8;
    wire c4_gen, c4_prop;

    // Block 0: bits [3:0]
    // c1 = g0 + p0*cin
    assign c1 = g[0] | (p[0] & cin);

    // c2 = g1 + p1*g0 + p1*p0*cin
    assign c2 = g[1] | (p[1] & g[0]) | (p[1] & p[0] & cin);

    // c3 = g2 + p2*g1 + p2*p1*g0 + p2*p1*p0*cin
    assign c3 = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & cin);

    // c4 = g3 + p3*g2 + p3*p2*g1 + p3*p2*p1*g0 + p3*p2*p1*p0*cin
    assign c4 = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & cin);

    // Block 1: bits [7:4]
    // c5 = g4 + p4*c4
    assign c5 = g[4] | (p[4] & c4);

    // c6 = g5 + p5*g4 + p5*p4*c4
    assign c6 = g[5] | (p[5] & g[4]) | (p[5] & p[4] & c4);

    // c7 = g6 + p6*g5 + p6*p5*g4 + p6*p5*p4*c4
    assign c7 = g[6] | (p[6] & g[5]) | (p[6] & p[5] & g[4]) | (p[6] & p[5] & p[4] & c4);

    // c8 = g7 + p7*g6 + p7*p6*g5 + p7*p6*p5*g4 + p7*p6*p5*p4*c4
    assign c8 = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5]) | (p[7] & p[6] & p[5] & g[4]) | (p[7] & p[6] & p[5] & p[4] & c4);

    // Compute sums
    assign sum[0] = p[0] ^ cin;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;
    assign sum[4] = p[4] ^ c4;
    assign sum[5] = p[5] ^ c5;
    assign sum[6] = p[6] ^ c6;
    assign sum[7] = p[7] ^ c7;

    assign cout = c8;
endmodule
