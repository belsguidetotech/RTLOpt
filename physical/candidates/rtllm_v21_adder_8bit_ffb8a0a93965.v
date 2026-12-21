module verified_adder_8bit(
    input [7:0] a, 
    input [7:0] b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Generate and propagate signals for each bit
    wire [7:0] g, p;
    genvar i;
    generate
        for (i = 0; i < 8; i = i + 1) begin : gen_gp
            assign g[i] = a[i] & b[i];
            assign p[i] = a[i] ^ b[i];
        end
    endgenerate

    // Carry lookahead logic for lower block (bits [3:0])
    wire c0, c1, c2, c3, c4;
    assign c0 = cin;
    assign c1 = g[0] | (p[0] & c0);
    assign c2 = g[1] | (p[1] & g[0]) | (p[1] & p[0] & c0);
    assign c3 = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & c0);
    assign c4 = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & c0);

    // Carry lookahead logic for upper block (bits [7:4])
    wire c4_lower, c5, c6, c7, c8;
    assign c4_lower = c4; // Internal carry into bit 4
    assign c5 = g[4] | (p[4] & c4_lower);
    assign c6 = g[5] | (p[5] & g[4]) | (p[5] & p[4] & c4_lower);
    assign c7 = g[6] | (p[6] & g[5]) | (p[6] & p[5] & g[4]) | (p[6] & p[5] & p[4] & c4_lower);
    assign c8 = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5]) | (p[7] & p[6] & p[5] & g[4]) | (p[7] & p[6] & p[5] & p[4] & c4_lower);

    // Sum generation
    assign sum[0] = p[0] ^ c0;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;
    assign sum[4] = p[4] ^ c4_lower;
    assign sum[5] = p[5] ^ c5;
    assign sum[6] = p[6] ^ c6;
    assign sum[7] = p[7] ^ c7;

    // Final carry out
    assign cout = c8;

endmodule
