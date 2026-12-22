module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [7:0] pp;
    wire [7:0] gg;
    wire [8:0] cy;

    // level 0 (cin folded into bit 0, P0' = 0)
    wire [7:0] g0l;
    wire [7:0] p0l;

    // level 1 (distance 1)
    wire [7:0] g1l;
    wire [7:0] p1l;

    // level 2 (distance 2)
    wire [7:0] g2l;
    wire [7:0] p2l;

    // level 3 (distance 4)
    wire [7:0] g3l;

    assign pp = a ^ b;
    assign gg = a & b;

    assign g0l[0] = gg[0] | (pp[0] & cin);
    assign p0l[0] = 1'b0;
    assign g0l[7:1] = gg[7:1];
    assign p0l[7:1] = pp[7:1];

    // L1
    assign g1l[0] = g0l[0];
    assign p1l[0] = p0l[0];
    assign g1l[1] = g0l[1] | (p0l[1] & g0l[0]);
    assign p1l[1] = p0l[1] & p0l[0];
    assign g1l[2] = g0l[2] | (p0l[2] & g0l[1]);
    assign p1l[2] = p0l[2] & p0l[1];
    assign g1l[3] = g0l[3] | (p0l[3] & g0l[2]);
    assign p1l[3] = p0l[3] & p0l[2];
    assign g1l[4] = g0l[4] | (p0l[4] & g0l[3]);
    assign p1l[4] = p0l[4] & p0l[3];
    assign g1l[5] = g0l[5] | (p0l[5] & g0l[4]);
    assign p1l[5] = p0l[5] & p0l[4];
    assign g1l[6] = g0l[6] | (p0l[6] & g0l[5]);
    assign p1l[6] = p0l[6] & p0l[5];
    assign g1l[7] = g0l[7] | (p0l[7] & g0l[6]);
    assign p1l[7] = p0l[7] & p0l[6];

    // L2
    assign g2l[0] = g1l[0];
    assign p2l[0] = p1l[0];
    assign g2l[1] = g1l[1];
    assign p2l[1] = p1l[1];
    assign g2l[2] = g1l[2] | (p1l[2] & g1l[0]);
    assign p2l[2] = p1l[2] & p1l[0];
    assign g2l[3] = g1l[3] | (p1l[3] & g1l[1]);
    assign p2l[3] = p1l[3] & p1l[1];
    assign g2l[4] = g1l[4] | (p1l[4] & g1l[2]);
    assign p2l[4] = p1l[4] & p1l[2];
    assign g2l[5] = g1l[5] | (p1l[5] & g1l[3]);
    assign p2l[5] = p1l[5] & p1l[3];
    assign g2l[6] = g1l[6] | (p1l[6] & g1l[4]);
    assign p2l[6] = p1l[6] & p1l[4];
    assign g2l[7] = g1l[7] | (p1l[7] & g1l[5]);
    assign p2l[7] = p1l[7] & p1l[5];

    // L3
    assign g3l[0] = g2l[0];
    assign g3l[1] = g2l[1];
    assign g3l[2] = g2l[2];
    assign g3l[3] = g2l[3];
    assign g3l[4] = g2l[4] | (p2l[4] & g2l[0]);
    assign g3l[5] = g2l[5] | (p2l[5] & g2l[1]);
    assign g3l[6] = g2l[6] | (p2l[6] & g2l[2]);
    assign g3l[7] = g2l[7] | (p2l[7] & g2l[3]);

    assign cy[0] = cin;
    assign cy[8:1] = g3l;

    assign sum = pp ^ cy[7:0];
    assign cout = cy[8];

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
