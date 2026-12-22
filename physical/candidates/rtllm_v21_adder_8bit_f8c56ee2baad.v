module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [7:0] p;
    wire [7:0] g;

    wire c1, c2, c3, c4;
    wire c5, c6, c7;
    wire G_lo, P_lo, G_hi, P_hi;

    assign p = a ^ b;
    assign g = a & b;

    // Low nibble group generate/propagate
    assign G_lo = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]);
    assign P_lo = p[3] & p[2] & p[1] & p[0];

    // High nibble group generate/propagate
    assign G_hi = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5]) | (p[7] & p[6] & p[5] & g[4]);
    assign P_hi = p[7] & p[6] & p[5] & p[4];

    // Low nibble carries
    assign c1 = g[0] | (p[0] & cin);
    assign c2 = g[1] | (p[1] & g[0]) | (p[1] & p[0] & cin);
    assign c3 = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & cin);

    // Carry into bit 4
    assign c4 = G_lo | (P_lo & cin);

    // High nibble carries
    assign c5 = g[4] | (p[4] & c4);
    assign c6 = g[5] | (p[5] & g[4]) | (p[5] & p[4] & c4);
    assign c7 = g[6] | (p[6] & g[5]) | (p[6] & p[5] & g[4]) | (p[6] & p[5] & p[4] & c4);

    assign cout = G_hi | (P_hi & c4);

    assign sum[0] = p[0] ^ cin;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;
    assign sum[4] = p[4] ^ c4;
    assign sum[5] = p[5] ^ c5;
    assign sum[6] = p[6] ^ c6;
    assign sum[7] = p[7] ^ c7;

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
