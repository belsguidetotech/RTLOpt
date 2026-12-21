module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Generate and Propagate signals for each bit
    wire [7:0] g, p;
    assign g = a & b;
    assign p = a ^ b;

    // Carry-lookahead logic for lower 4 bits (bits 0-3)
    wire c0, c1, c2, c3, c4;
    assign c0 = cin;
    assign c1 = g[0] | (p[0] & c0);
    assign c2 = g[1] | (p[1] & g[0]) | (p[1] & p[0] & c0);
    assign c3 = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & c0);
    assign c4 = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & c0);

    // Carry-lookahead logic for upper 4 bits (bits 4-7) - two versions for carry-select
    // Version with carry-in = 0 (c4_0 = c4)
    wire c4_0, c5_0, c6_0, c7_0, c8_0;
    assign c4_0 = c4;
    assign c5_0 = g[4] | (p[4] & c4_0);
    assign c6_0 = g[5] | (p[5] & g[4]) | (p[5] & p[4] & c4_0);
    assign c7_0 = g[6] | (p[6] & g[5]) | (p[6] & p[5] & g[4]) | (p[6] & p[5] & p[4] & c4_0);
    assign c8_0 = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5]) | (p[7] & p[6] & p[5] & g[4]) | (p[7] & p[6] & p[5] & p[4] & c4_0);

    // Version with carry-in = 1 (c4_1 = 1'b1)
    wire c5_1, c6_1, c7_1, c8_1;
    assign c5_1 = g[4] | (p[4] & 1'b1);
    assign c6_1 = g[5] | (p[5] & g[4]) | (p[5] & p[4] & 1'b1);
    assign c7_1 = g[6] | (p[6] & g[5]) | (p[6] & p[5] & g[4]) | (p[6] & p[5] & p[4] & 1'b1);
    assign c8_1 = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5]) | (p[7] & p[6] & p[5] & g[4]) | (p[7] & p[6] & p[5] & p[4] & 1'b1);

    // Carry-select multiplexers for upper block carries
    wire c5_sel, c6_sel, c7_sel, c8_sel;
    assign c5_sel = c4 ? c5_1 : c5_0;
    assign c6_sel = c4 ? c6_1 : c6_0;
    assign c7_sel = c4 ? c7_1 : c7_0;
    assign c8_sel = c4 ? c8_1 : c8_0;

    // Compute sums
    assign sum[0] = p[0] ^ c0;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;
    assign sum[4] = p[4] ^ c4;
    assign sum[5] = p[5] ^ c5_sel;
    assign sum[6] = p[6] ^ c6_sel;
    assign sum[7] = p[7] ^ c7_sel;

    // Final carry-out
    assign cout = c8_sel;

endmodule
