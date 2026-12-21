module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout
);

    // Internal carry signals
    wire [3:0] c0;      // carries within lower CLA (bits 0-3)
    wire [3:0] c1;      // carries within upper CLA (bits 4-7)
    wire g0, p0;        // group generate/propagate for lower CLA
    wire g1, p1;        // group generate/propagate for upper CLA
    wire c4;            // carry into bit 4 (from lower group)

    // 4-bit CLA for lower bits [3:0]
    cla_4bit cla_lower (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum[3:0]),
        .cout(c0[3]),
        .g(g0),
        .p(p0)
    );

    // 4-bit CLA for upper bits [7:4]
    cla_4bit cla_upper (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(c4),
        .sum(sum[7:4]),
        .cout(c1[3]),
        .g(g1),
        .p(p1)
    );

    // Compute carry into upper group (c4)
    assign c4 = g0 | (p0 & cin);

    // Final carry out is the carry out of the upper CLA
    assign cout = c1[3];

endmodule

// 4-bit Carry-Lookahead Adder module
module cla_4bit(
    input [3:0] a, b,
    input cin,
    output [3:0] sum,
    output cout,
    output g, p
);

    wire [3:0] gi, pi;   // per-bit generate and propagate
    wire [4:0] c;        // internal carries: c[0]=cin, c[1], c[2], c[3], cout=c[4]

    // Bit-level generate and propagate
    assign gi[0] = a[0] & b[0];
    assign gi[1] = a[1] & b[1];
    assign gi[2] = a[2] & b[2];
    assign gi[3] = a[3] & b[3];

    assign pi[0] = a[0] ^ b[0];
    assign pi[1] = a[1] ^ b[1];
    assign pi[2] = a[2] ^ b[2];
    assign pi[3] = a[3] ^ b[3];

    // Carry lookahead equations
    assign c[0] = cin;
    assign c[1] = gi[0] | (pi[0] & c[0]);
    assign c[2] = gi[1] | (pi[1] & gi[0]) | (pi[1] & pi[0] & c[0]);
    assign c[3] = gi[2] | (pi[2] & gi[1]) | (pi[2] & pi[1] & gi[0]) | (pi[2] & pi[1] & pi[0] & c[0]);
    assign c[4] = gi[3] | (pi[3] & gi[2]) | (pi[3] & pi[2] & gi[1]) | (pi[3] & pi[2] & pi[1] & gi[0]) | (pi[3] & pi[2] & pi[1] & pi[0] & c[0]);

    // Sum outputs
    assign sum[0] = a[0] ^ b[0] ^ c[0];
    assign sum[1] = a[1] ^ b[1] ^ c[1];
    assign sum[2] = a[2] ^ b[2] ^ c[2];
    assign sum[3] = a[3] ^ b[3] ^ c[3];

    // Group generate and propagate
    assign g = gi[3] | (pi[3] & gi[2]) | (pi[3] & pi[2] & gi[1]) | (pi[3] & pi[2] & pi[1] & gi[0]);
    assign p = pi[3] & pi[2] & pi[1] & pi[0];

    // Output carry
    assign cout = c[4];

endmodule
