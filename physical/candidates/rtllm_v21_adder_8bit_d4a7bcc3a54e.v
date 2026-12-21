module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout
);

    // Group propagate and generate signals for lower and upper nibbles
    wire [3:0] p0, g0;  // lower nibble (bits 0-3)
    wire [3:0] p1, g1;  // upper nibble (bits 4-7)
    wire c0, c1, c2, c3, c4;  // internal carries for lower CLA
    wire c4_in, c5, c6, c7, c8;  // internal carries for upper CLA (c4_in = carry into bit 4)

    // Compute propagate and generate for each bit in lower nibble
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_lower_pg
            assign p0[i] = a[i] ^ b[i];
            assign g0[i] = a[i] & b[i];
        end
    endgenerate

    // Compute propagate and generate for each bit in upper nibble
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_upper_pg
            assign p1[i] = a[4+i] ^ b[4+i];
            assign g1[i] = a[4+i] & b[4+i];
        end
    endgenerate

    // 4-bit CLA for lower nibble (bits 0-3)
    // Carry equations:
    // c0 = cin
    // c1 = g0[0] | (p0[0] & c0)
    // c2 = g0[1] | (p0[1] & g0[0]) | (p0[1] & p0[0] & c0)
    // c3 = g0[2] | (p0[2] & g0[1]) | (p0[2] & p0[1] & g0[0]) | (p0[2] & p0[1] & p0[0] & c0)
    // c4 = g0[3] | (p0[3] & g0[2]) | (p0[3] & p0[2] & g0[1]) | (p0[3] & p0[2] & p0[1] & g0[0]) | (p0[3] & p0[2] & p0[1] & p0[0] & c0)
    assign c0 = cin;
    assign c1 = g0[0] | (p0[0] & c0);
    assign c2 = g0[1] | (p0[1] & g0[0]) | (p0[1] & p0[0] & c0);
    assign c3 = g0[2] | (p0[2] & g0[1]) | (p0[2] & p0[1] & g0[0]) | (p0[2] & p0[1] & p0[0] & c0);
    assign c4 = g0[3] | (p0[3] & g0[2]) | (p0[3] & p0[2] & g0[1]) | (p0[3] & p0[2] & p0[1] & g0[0]) | (p0[3] & p0[2] & p0[1] & p0[0] & c0);

    // Compute sum for lower nibble
    assign sum[0] = p0[0] ^ c0;
    assign sum[1] = p0[1] ^ c1;
    assign sum[2] = p0[2] ^ c2;
    assign sum[3] = p0[3] ^ c3;

    // Group propagate and generate for lower nibble (used by carry-select)
    wire lower_propagate, lower_generate;
    assign lower_propagate = p0[3] & p0[2] & p0[1] & p0[0];
    assign lower_generate = g0[3] | (p0[3] & g0[2]) | (p0[3] & p0[2] & g0[1]) | (p0[3] & p0[2] & p0[1] & g0[0]);

    // Carry into upper nibble (c4_in)
    assign c4_in = lower_generate | (lower_propagate & cin);

    // 4-bit CLA for upper nibble (bits 4-7)
    // Carry equations:
    // c5 = g1[0] | (p1[0] & c4_in)
    // c6 = g1[1] | (p1[1] & g1[0]) | (p1[1] & p1[0] & c4_in)
    // c7 = g1[2] | (p1[2] & g1[1]) | (p1[2] & p1[1] & g1[0]) | (p1[2] & p1[1] & p1[0] & c4_in)
    // c8 = g1[3] | (p1[3] & g1[2]) | (p1[3] & p1[2] & g1[1]) | (p1[3] & p1[2] & p1[1] & g1[0]) | (p1[3] & p1[2] & p1[1] & p1[0] & c4_in)
    assign c5 = g1[0] | (p1[0] & c4_in);
    assign c6 = g1[1] | (p1[1] & g1[0]) | (p1[1] & p1[0] & c4_in);
    assign c7 = g1[2] | (p1[2] & g1[1]) | (p1[2] & p1[1] & g1[0]) | (p1[2] & p1[1] & p1[0] & c4_in);
    assign c8 = g1[3] | (p1[3] & g1[2]) | (p1[3] & p1[2] & g1[1]) | (p1[3] & p1[2] & p1[1] & g1[0]) | (p1[3] & p1[2] & p1[1] & p1[0] & c4_in);

    // Compute sum for upper nibble
    assign sum[4] = p1[0] ^ c4_in;
    assign sum[5] = p1[1] ^ c5;
    assign sum[6] = p1[2] ^ c6;
    assign sum[7] = p1[3] ^ c7;

    // Final carry out
    assign cout = c8;

endmodule
