module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry signals for lower nibble
    wire [4:0] c0;

    // Generate and propagate for lower nibble (bits 0-3)
    wire [3:0] g0, p0;
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_lower
            assign g0[i] = a[i] & b[i];
            assign p0[i] = a[i] ^ b[i];
        end
    endgenerate

    // Carry-lookahead for lower nibble
    assign c0[0] = cin;
    assign c0[1] = g0[0] | (p0[0] & c0[0]);
    assign c0[2] = g0[1] | (p0[1] & g0[0]) | (p0[1] & p0[0] & c0[0]);
    assign c0[3] = g0[2] | (p0[2] & g0[1]) | (p0[2] & p0[1] & g0[0]) | (p0[2] & p0[1] & p0[0] & c0[0]);
    assign c0[4] = g0[3] | (p0[3] & g0[2]) | (p0[3] & p0[2] & g0[1]) | (p0[3] & p0[2] & p0[1] & g0[0]) | (p0[3] & p0[2] & p0[1] & p0[0] & c0[0]);

    // Internal carry signals for upper nibble
    wire [4:0] c1;

    // Generate and propagate for upper nibble (bits 4-7)
    wire [3:0] g1, p1;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_upper
            assign g1[i] = a[i+4] & b[i+4];
            assign p1[i] = a[i+4] ^ b[i+4];
        end
    endgenerate

    // Carry-lookahead for upper nibble with carry-in = c0[4]
    assign c1[0] = c0[4];
    assign c1[1] = g1[0] | (p1[0] & c1[0]);
    assign c1[2] = g1[1] | (p1[1] & g1[0]) | (p1[1] & p1[0] & c1[0]);
    assign c1[3] = g1[2] | (p1[2] & g1[1]) | (p1[2] & p1[1] & g1[0]) | (p1[2] & p1[1] & p1[0] & c1[0]);
    assign c1[4] = g1[3] | (p1[3] & g1[2]) | (p1[3] & p1[2] & g1[1]) | (p1[3] & p1[2] & p1[1] & g1[0]) | (p1[3] & p1[2] & p1[1] & p1[0] & c1[0]);

    // Compute sums
    assign sum[0] = p0[0] ^ c0[0];
    assign sum[1] = p0[1] ^ c0[1];
    assign sum[2] = p0[2] ^ c0[2];
    assign sum[3] = p0[3] ^ c0[3];
    assign sum[4] = p1[0] ^ c1[0];
    assign sum[5] = p1[1] ^ c1[1];
    assign sum[6] = p1[2] ^ c1[2];
    assign sum[7] = p1[3] ^ c1[3];

    assign cout = c1[4];

endmodule
