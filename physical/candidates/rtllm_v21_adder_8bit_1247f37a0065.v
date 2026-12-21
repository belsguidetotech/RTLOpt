module full_adder (
    input a,
    input b,
    input cin,
    output sum,
    output cout
);
    assign {cout, sum} = a + b + cin;
endmodule

module cla_4bit (
    input [3:0] a,
    input [3:0] b,
    input cin,
    output [3:0] sum,
    output cout,
    output [3:0] G,
    output [3:0] P
);
    wire [3:0] g, p;
    wire [4:0] c;

    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_prop_gen
            assign g[i] = a[i] & b[i];
            assign p[i] = a[i] ^ b[i];
        end
    endgenerate

    assign G = g;
    assign P = p;

    assign c[0] = cin;
    assign c[1] = g[0] | (p[0] & c[0]);
    assign c[2] = g[1] | (p[1] & g[0]) | (p[1] & p[0] & c[0]);
    assign c[3] = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & c[0]);
    assign c[4] = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & c[0]);

    assign cout = c[4];

    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_sum
            assign sum[i] = p[i] ^ c[i];
        end
    endgenerate
endmodule

module verified_adder_8bit (
    input [7:0] a,
    input [7:0] b,
    input cin,
    output [7:0] sum,
    output cout
);
    wire [3:0] sum_low;
    wire cout_low;
    wire [3:0] sum_high;
    wire cout_high;

    wire [3:0] G_low, P_low;
    wire [3:0] G_high, P_high;

    cla_4bit cla_lower (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum_low),
        .cout(cout_low),
        .G(G_low),
        .P(P_low)
    );

    cla_4bit cla_upper (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(cout_low),
        .sum(sum_high),
        .cout(cout_high),
        .G(G_high),
        .P(P_high)
    );

    assign sum = {sum_high, sum_low};
    assign cout = cout_high;
endmodule
