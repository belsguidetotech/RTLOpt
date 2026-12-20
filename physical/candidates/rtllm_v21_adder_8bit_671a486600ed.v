module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Generate and Propagate signals for each bit
    wire [7:0] g, p;
    assign g = a & b;
    assign p = a ^ b;

    // Carry-lookahead logic for lower nibble (bits 0-3)
    wire c0, c1, c2, c3, c4_0, c4_1;
    assign c0 = cin;
    assign c1 = g[0] | (p[0] & c0);
    assign c2 = g[1] | (p[1] & g[0]) | (p[1] & p[0] & c0);
    assign c3 = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & c0);
    assign c4_0 = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & c0);
    assign c4_1 = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & 1'b1);

    // Carry-lookahead logic for upper nibble (bits 4-7)
    wire c4, c5, c6, c7, c8;
    // Select carry into bit 4 based on cin (0 or 1) for the lower nibble
    assign c4 = cin ? c4_1 : c4_0;

    assign c5 = g[4] | (p[4] & c4);
    assign c6 = g[5] | (p[5] & g[4]) | (p[5] & p[4] & c4);
    assign c7 = g[6] | (p[6] & g[5]) | (p[6] & p[5] & g[4]) | (p[6] & p[5] & p[4] & c4);
    assign c8 = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5]) | (p[7] & p[6] & p[5] & g[4]) | (p[7] & p[6] & p[5] & p[4] & c4);

    // Sum generation
    assign sum[0] = p[0] ^ c0;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;
    assign sum[4] = p[4] ^ c4;
    assign sum[5] = p[5] ^ c5;
    assign sum[6] = p[6] ^ c6;
    assign sum[7] = p[7] ^ c7;

    assign cout = c8;

endmodule
