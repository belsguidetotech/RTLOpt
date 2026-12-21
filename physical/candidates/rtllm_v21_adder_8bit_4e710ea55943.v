module verified_adder_8bit(
    input [7:0] a,
    input [7:0] b,
    input cin,
    output [7:0] sum,
    output cout
);

    wire [7:0] p;
    wire [7:0] g;
    wire c0;
    wire c1;
    wire c2;
    wire c3;
    wire c4;
    wire c5;
    wire c6;
    wire c7;
    wire c8;
    wire g0;
    wire p0;
    wire g1;
    wire p1;

    assign p = a ^ b;
    assign g = a & b;
    assign c0 = cin;

    assign g0 = g[3] |
                (p[3] & g[2]) |
                (p[3] & p[2] & g[1]) |
                (p[3] & p[2] & p[1] & g[0]);

    assign p0 = p[3] & p[2] & p[1] & p[0];

    assign g1 = g[7] |
                (p[7] & g[6]) |
                (p[7] & p[6] & g[5]) |
                (p[7] & p[6] & p[5] & g[4]);

    assign p1 = p[7] & p[6] & p[5] & p[4];

    assign c1 = g[0] |
                (p[0] & c0);

    assign c2 = g[1] |
                (p[1] & g[0]) |
                (p[1] & p[0] & c0);

    assign c3 = g[2] |
                (p[2] & g[1]) |
                (p[2] & p[1] & g[0]) |
                (p[2] & p[1] & p[0] & c0);

    assign c4 = g0 | (p0 & c0);

    assign c5 = g[4] |
                (p[4] & c4);

    assign c6 = g[5] |
                (p[5] & g[4]) |
                (p[5] & p[4] & c4);

    assign c7 = g[6] |
                (p[6] & g[5]) |
                (p[6] & p[5] & g[4]) |
                (p[6] & p[5] & p[4] & c4);

    assign c8 = g1 | (p1 & c4);

    assign sum[0] = p[0] ^ c0;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;
    assign sum[4] = p[4] ^ c4;
    assign sum[5] = p[5] ^ c5;
    assign sum[6] = p[6] ^ c6;
    assign sum[7] = p[7] ^ c7;

    assign cout = c8;

endmodule
