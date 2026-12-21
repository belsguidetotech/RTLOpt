module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry wires
    wire [7:0] carry;
    wire [1:0] group_propagate, group_generate;
    wire [1:0] group_carry_in;

    // 4-bit CLA block for bits [3:0]
    cla_4bit cla_0 (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum[3:0]),
        .cout(carry[3]),
        .P(group_propagate[0]),
        .G(group_generate[0])
    );

    // 4-bit CLA block for bits [7:4]
    cla_4bit cla_1 (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(group_carry_in[1]),
        .sum(sum[7:4]),
        .cout(carry[7]),
        .P(group_propagate[1]),
        .G(group_generate[1])
    );

    // Top-level carry lookahead unit
    // Compute carry into group 1 (c[4]) from cin, P0, G0, P1, G1
    assign group_carry_in[1] = group_generate[0] | (group_propagate[0] & cin);

    // Compute final carry out (cout) = c[8]
    assign cout = group_generate[1] | (group_propagate[1] & group_carry_in[1]);

endmodule

module cla_4bit(
    input [3:0] a, b,
    input cin,
    output [3:0] sum,
    output cout,
    output P,
    output G);

    // Bit-level propagate and generate signals
    wire [3:0] p, g;
    wire [4:0] c;

    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin: bit_loop
            assign p[i] = a[i] ^ b[i];
            assign g[i] = a[i] & b[i];
        end
    endgenerate

    // Carry lookahead equations
    assign c[0] = cin;
    assign c[1] = g[0] | (p[0] & c[0]);
    assign c[2] = g[1] | (p[1] & g[0]) | (p[1] & p[0] & c[0]);
    assign c[3] = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & c[0]);
    assign c[4] = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & c[0]);

    // Sum outputs
    assign sum[0] = p[0] ^ c[0];
    assign sum[1] = p[1] ^ c[1];
    assign sum[2] = p[2] ^ c[2];
    assign sum[3] = p[3] ^ c[3];

    // Group propagate and generate
    assign P = p[3] & p[2] & p[1] & p[0];
    assign G = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]);

    // Carry out is c[4]
    assign cout = c[4];

endmodule
