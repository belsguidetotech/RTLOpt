module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry signals
    wire [4:0] carry;

    // Instantiate lower 4-bit CLA block
    carry_lookahead_4bit cla_lower (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum[3:0]),
        .cout(carry[0]),
        .P(P3_0),
        .G(G3_0)
    );

    // Instantiate upper 4-bit carry-select block
    carry_select_4bit csa_upper (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(carry[0]),
        .P(P3_0),
        .G(G3_0),
        .sum(sum[7:4]),
        .cout(carry[1])
    );

    assign cout = carry[1];

endmodule

module carry_lookahead_4bit(
    input [3:0] a, b,
    input cin,
    output [3:0] sum,
    output cout,
    output [3:0] P,
    output [3:0] G);

    // Generate propagate and generate signals
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_pg
            assign P[i] = a[i] ^ b[i];
            assign G[i] = a[i] & b[i];
        end
    endgenerate

    // Compute carries using CLA equations
    wire c0, c1, c2, c3;
    assign c0 = cin;
    assign c1 = G[0] | (P[0] & c0);
    assign c2 = G[1] | (P[1] & G[0]) | (P[1] & P[0] & c0);
    assign c3 = G[2] | (P[2] & G[1]) | (P[2] & P[1] & G[0]) | (P[2] & P[1] & P[0] & c0);
    assign cout = G[3] | (P[3] & G[2]) | (P[3] & P[2] & G[1]) | (P[3] & P[2] & P[1] & G[0]) | (P[3] & P[2] & P[1] & P[0] & c0);

    // Compute sums
    assign sum[0] = P[0] ^ c0;
    assign sum[1] = P[1] ^ c1;
    assign sum[2] = P[2] ^ c2;
    assign sum[3] = P[3] ^ c3;

endmodule

module carry_select_4bit(
    input [3:0] a, b,
    input cin,
    input [3:0] P,
    input [3:0] G,
    output [3:0] sum,
    output cout);

    // Internal carry paths for carry-select
    wire [3:0] sum_low, sum_high;
    wire c4_low, c4_high;

    // Low path: assume cin=0
    carry_ripple_4bit ripple_low (
        .a(a),
        .b(b),
        .cin(1'b0),
        .sum(sum_low),
        .cout(c4_low)
    );

    // High path: assume cin=1
    carry_ripple_4bit ripple_high (
        .a(a),
        .b(b),
        .cin(1'b1),
        .sum(sum_high),
        .cout(c4_high)
    );

    // Select correct path based on actual carry-in
    assign sum = (cin) ? sum_high : sum_low;
    assign cout = (cin) ? c4_high : c4_low;

endmodule

module carry_ripple_4bit(
    input [3:0] a, b,
    input cin,
    output [3:0] sum,
    output cout);

    wire [3:0] c;

    full_adder FA0 (.a(a[0]), .b(b[0]), .cin(cin), .sum(sum[0]), .cout(c[0]));
    full_adder FA1 (.a(a[1]), .b(b[1]), .cin(c[0]), .sum(sum[1]), .cout(c[1]));
    full_adder FA2 (.a(a[2]), .b(b[2]), .cin(c[1]), .sum(sum[2]), .cout(c[2]));
    full_adder FA3 (.a(a[3]), .b(b[3]), .cin(c[2]), .sum(sum[3]), .cout(c[3]));

    assign cout = c[3];

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
