module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // 4-bit CLA block for bits [3:0]
    wire [3:0] sum_lo, p_lo, g_lo;
    wire c4;

    cla_4bit cla_lo (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum_lo),
        .p(p_lo),
        .g(g_lo),
        .cout(c4)
    );

    // 4-bit CLA block for bits [7:4]
    wire [3:0] sum_hi, p_hi, g_hi;
    wire c8;

    cla_4bit cla_hi (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(c4),
        .sum(sum_hi),
        .p(p_hi),
        .g(g_hi),
        .cout(c8)
    );

    assign sum = {sum_hi, sum_lo};
    assign cout = c8;

endmodule

module cla_4bit(
    input [3:0] a, b,
    input cin,
    output [3:0] sum,
    output [3:0] p, g,
    output cout);

    // Propagate and Generate signals
    assign p = a ^ b;
    assign g = a & b;

    // Carry lookahead logic
    wire c0, c1, c2, c3;

    assign c0 = cin;
    assign c1 = g[0] | (p[0] & c0);
    assign c2 = g[1] | (p[1] & g[0]) | (p[1] & p[0] & c0);
    assign c3 = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & c0);
    assign cout = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & c0);

    // Sum generation
    assign sum[0] = p[0] ^ c0;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;

endmodule
