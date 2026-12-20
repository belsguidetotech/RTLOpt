module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry signals for CLA blocks
    wire [3:0] sum_low;
    wire [3:0] sum_high;
    wire [1:0] g; // group generate: g[0] for bits [3:0], g[1] for bits [7:4]
    wire [1:0] p; // group propagate: p[0] for bits [3:0], p[1] for bits [7:4]
    wire [2:0] c; // carries: c[0]=cin, c[1]=carry into bit1, ..., c[4]=carry into bit4, c[5]=carry into bit5, c[6]=carry into bit6, c[7]=carry into bit7, c[8]=cout
    wire c4_in;   // carry into bit 4 (computed via lookahead from low block)

    // Low 4-bit CLA block (bits [3:0])
    cla_4bit #(.BIT_LOW(0)) u_cla_low (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum_low),
        .cout(c4_in),
        .g(g[0]),
        .p(p[0])
    );

    // High 4-bit CLA block (bits [7:4])
    cla_4bit #(.BIT_LOW(4)) u_cla_high (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(c4_in),
        .sum(sum_high),
        .cout(cout),
        .g(g[1]),
        .p(p[1])
    );

    assign sum = {sum_high, sum_low};

endmodule

// 4-bit Carry-Lookahead Adder module
module cla_4bit #(
    parameter BIT_LOW = 0
)(
    input [3:0] a,
    input [3:0] b,
    input cin,
    output [3:0] sum,
    output cout,
    output g,
    output p
);

    wire [3:0] gi; // generate per bit
    wire [3:0] pi; // propagate per bit
    wire [4:0] c;  // carries: c[0]=cin, c[1]..c[4] internal, c[4]=cout

    // Compute per-bit generate and propagate
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_fa
            assign gi[i] = a[i] & b[i];
            assign pi[i] = a[i] ^ b[i];
        end
    endgenerate

    // Carry lookahead logic
    assign c[0] = cin;
    assign c[1] = gi[0] | (pi[0] & c[0]);
    assign c[2] = gi[1] | (pi[1] & gi[0]) | (pi[1] & pi[0] & c[0]);
    assign c[3] = gi[2] | (pi[2] & gi[1]) | (pi[2] & pi[1] & gi[0]) | (pi[2] & pi[1] & pi[0] & c[0]);
    assign c[4] = gi[3] | (pi[3] & gi[2]) | (pi[3] & pi[2] & gi[1]) | (pi[3] & pi[2] & pi[1] & gi[0]) | (pi[3] & pi[2] & pi[1] & pi[0] & c[0]);

    // Sum computation
    assign sum[0] = pi[0] ^ c[0];
    assign sum[1] = pi[1] ^ c[1];
    assign sum[2] = pi[2] ^ c[2];
    assign sum[3] = pi[3] ^ c[3];

    // Group generate and propagate for higher-level carry-select
    // g = g3 | p3&g2 | p3&p2&g1 | p3&p2&p1&g0
    assign g = gi[3] | (pi[3] & gi[2]) | (pi[3] & pi[2] & gi[1]) | (pi[3] & pi[2] & pi[1] & gi[0]);
    // p = p3 & p2 & p1 & p0
    assign p = pi[3] & pi[2] & pi[1] & pi[0];

    // Output carry
    assign cout = c[4];

endmodule
