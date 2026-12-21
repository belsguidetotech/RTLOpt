module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry signals for CLA blocks
    wire [3:0] sum0;      // Sum for bits [3:0]
    wire [3:0] sum1;      // Sum for bits [7:4]
    wire p0, g0;          // Propagate and generate for lower CLA block (bits [3:0])
    wire p1, g1;          // Propagate and generate for upper CLA block (bits [7:4])
    wire c1_in;           // Carry into upper CLA block

    // Instantiate lower 4-bit CLA block (bits [3:0])
    cla_4bit cla_lower (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum0),
        .p(p0),
        .g(g0)
    );

    // Instantiate upper 4-bit CLA block (bits [7:4])
    cla_4bit cla_upper (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(c1_in),
        .sum(sum1),
        .p(p1),
        .g(g1)
    );

    // Carry-select logic to compute carry into upper block
    assign c1_in = g0 | (p0 & cin);

    // Assign final outputs
    assign sum = {sum1, sum0};
    assign cout = g1 | (p1 & c1_in);

endmodule

// 4-bit Carry-Lookahead Adder module
module cla_4bit (
    input [3:0] a,
    input [3:0] b,
    input cin,
    output [3:0] sum,
    output p,       // Group propagate
    output g        // Group generate
);

    wire [3:0] Pi, Gi;  // Bit-level propagate and generate
    wire [4:0] c;       // Internal carries: c[0]=cin, c[4]=cout

    // Compute propagate and generate for each bit
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_bits
            assign Pi[i] = a[i] ^ b[i];
            assign Gi[i] = a[i] & b[i];
        end
    endgenerate

    // Carry lookahead logic
    assign c[0] = cin;
    assign c[1] = Gi[0] | (Pi[0] & c[0]);
    assign c[2] = Gi[1] | (Pi[1] & Gi[0]) | (Pi[1] & Pi[0] & c[0]);
    assign c[3] = Gi[2] | (Pi[2] & Gi[1]) | (Pi[2] & Pi[1] & Gi[0]) | (Pi[2] & Pi[1] & Pi[0] & c[0]);
    assign c[4] = Gi[3] | (Pi[3] & Gi[2]) | (Pi[3] & Pi[2] & Gi[1]) | (Pi[3] & Pi[2] & Pi[1] & Gi[0]) | (Pi[3] & Pi[2] & Pi[1] & Pi[0] & c[0]);

    // Compute sum bits
    assign sum[0] = Pi[0] ^ c[0];
    assign sum[1] = Pi[1] ^ c[1];
    assign sum[2] = Pi[2] ^ c[2];
    assign sum[3] = Pi[3] ^ c[3];

    // Group propagate and generate
    // Group propagate: all bits propagate (P3 & P2 & P1 & P0)
    assign p = Pi[3] & Pi[2] & Pi[1] & Pi[0];
    // Group generate: computed from carry-out expression without cin
    assign g = Gi[3] | (Pi[3] & Gi[2]) | (Pi[3] & Pi[2] & Gi[1]) | (Pi[3] & Pi[2] & Pi[1] & Gi[0]);

endmodule
