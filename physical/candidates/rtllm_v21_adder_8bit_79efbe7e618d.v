module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [7:0] p, g;
    wire [8:0] cc;
    wire G0, P0, G1, P1;

    assign p = a ^ b;
    assign g = a & b;

    assign cc[0] = cin;

    // Lower nibble group generate/propagate
    assign G0 = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]);
    assign P0 = p[3] & p[2] & p[1] & p[0];

    // Upper nibble group generate/propagate
    assign G1 = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5]) | (p[7] & p[6] & p[5] & g[4]);
    assign P1 = p[7] & p[6] & p[5] & p[4];

    // Lower nibble carries (flattened)
    assign cc[1] = g[0] | (p[0] & cin);
    assign cc[2] = g[1] | (p[1] & g[0]) | (p[1] & p[0] & cin);
    assign cc[3] = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & cin);
    assign cc[4] = G0 | (P0 & cin);

    // Upper nibble carries (flattened, starting from cc[4])
    assign cc[5] = g[4] | (p[4] & cc[4]);
    assign cc[6] = g[5] | (p[5] & g[4]) | (p[5] & p[4] & cc[4]);
    assign cc[7] = g[6] | (p[6] & g[5]) | (p[6] & p[5] & g[4]) | (p[6] & p[5] & p[4] & cc[4]);
    assign cc[8] = G1 | (P1 & cc[4]);

    assign sum = p ^ cc[7:0];
    assign cout = cc[8];

endmodule
