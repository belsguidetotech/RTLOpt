module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry signals for CLA blocks
    wire [3:0] c0;  // carries within lower CLA (bits 0-3)
    wire [3:0] c1;  // carries within upper CLA (bits 4-7)
    wire g0, p0;    // group generate/propagate for lower CLA
    wire g1, p1;    // group generate/propagate for upper CLA
    wire c4;        // carry into upper CLA (from lower CLA)

    // Instantiate lower 4-bit CLA (bits [3:0])
    cla_4bit cla_lower (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum[3:0]),
        .cout(c0[3]),
        .g(g0),
        .p(p0)
    );

    // Instantiate upper 4-bit CLA (bits [7:4])
    cla_4bit cla_upper (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(c4),
        .sum(sum[7:4]),
        .cout(c1[3]),
        .g(g1),
        .p(p1)
    );

    // Compute carry into upper CLA (c4)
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
    output g,       // group generate
    output p        // group propagate
);

    // Compute propagate and generate for each bit
    wire [3:0] pg, gg;
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_bits
            assign pg[i] = a[i] ^ b[i];
            assign gg[i] = a[i] & b[i];
        end
    endgenerate

    // Group propagate is AND of all bit propagates
    assign p = pg[0] & pg[1] & pg[2] & pg[3];
    // Group generate is standard CLA expression
    assign g = gg[3] |
               (pg[3] & gg[2]) |
               (pg[3] & pg[2] & gg[1]) |
               (pg[3] & pg[2] & pg[1] & gg[0]);

    // Compute carries
    wire c0, c1, c2, c3;
    assign c0 = cin;
    assign c1 = gg[0] | (pg[0] & c0);
    assign c2 = gg[1] | (pg[1] & gg[0]) | (pg[1] & pg[0] & c0);
    assign c3 = gg[2] | (pg[2] & gg[1]) | (pg[2] & pg[1] & gg[0]) | (pg[2] & pg[1] & pg[0] & c0);
    assign cout = gg[3] | (pg[3] & gg[2]) | (pg[3] & pg[2] & gg[1]) | (pg[3] & pg[2] & pg[1] & gg[0]) | (pg[3] & pg[2] & pg[1] & pg[0] & c0);

    // Compute sums
    assign sum[0] = pg[0] ^ c0;
    assign sum[1] = pg[1] ^ c1;
    assign sum[2] = pg[2] ^ c2;
    assign sum[3] = pg[3] ^ c3;

endmodule
