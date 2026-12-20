module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // 4-bit CLA block for bits [3:0]
    wire [3:0] sum_low;
    wire [3:0] g_low, p_low;
    wire c4;

    cla_4bit cla_low (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum_low),
        .g(g_low),
        .p(p_low),
        .cout(c4)
    );

    // 4-bit CLA block for bits [7:4]
    wire [3:0] sum_high;
    wire [3:0] g_high, p_high;
    wire c8;

    cla_4bit cla_high (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(c4),
        .sum(sum_high),
        .g(g_high),
        .p(p_high),
        .cout(c8)
    );

    assign sum = {sum_high, sum_low};
    assign cout = c8;

endmodule

module cla_4bit(
    input [3:0] a, b,
    input cin,
    output [3:0] sum,
    output [3:0] g, p,
    output cout);

    // Generate and Propagate signals
    assign g[0] = a[0] & b[0];
    assign g[1] = a[1] & b[1];
    assign g[2] = a[2] & b[2];
    assign g[3] = a[3] & b[3];

    assign p[0] = a[0] ^ b[0];
    assign p[1] = a[1] ^ b[1];
    assign p[2] = a[2] ^ b[2];
    assign p[3] = a[3] ^ b[3];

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
