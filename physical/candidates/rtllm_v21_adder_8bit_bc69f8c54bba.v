module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout
);

    // Lower 4-bit block (bits 0-3)
    wire [3:0] g_low, p_low;
    wire c0, c1, c2, c3, c4;

    genvar i_low;
    generate
        for (i_low = 0; i_low < 4; i_low = i_low + 1) begin : gen_g_low
            assign g_low[i_low] = a[i_low] & b[i_low];
            assign p_low[i_low] = a[i_low] ^ b[i_low];
        end
    endgenerate

    assign c0 = cin;
    assign c1 = g_low[0] | (p_low[0] & c0);
    assign c2 = g_low[1] | (p_low[1] & g_low[0]) | (p_low[1] & p_low[0] & c0);
    assign c3 = g_low[2] | (p_low[2] & g_low[1]) | (p_low[2] & p_low[1] & g_low[0]) | (p_low[2] & p_low[1] & p_low[0] & c0);
    assign c4 = g_low[3] | (p_low[3] & g_low[2]) | (p_low[3] & p_low[2] & g_low[1]) | (p_low[3] & p_low[2] & p_low[1] & g_low[0]) | (p_low[3] & p_low[2] & p_low[1] & p_low[0] & c0);

    // Upper 4-bit block (bits 4-7) with dual carry computation
    wire [3:0] g_high, p_high;
    wire c4_zero, c5_zero, c6_zero, c7_zero, c8_zero;
    wire c4_one, c5_one, c6_one, c7_one, c8_one;
    wire c4_sel, c5_sel, c6_sel, c7_sel, c8_sel;

    genvar i_high;
    generate
        for (i_high = 0; i_high < 4; i_high = i_high + 1) begin : gen_g_high
            assign g_high[i_high] = a[4 + i_high] & b[4 + i_high];
            assign p_high[i_high] = a[4 + i_high] ^ b[4 + i_high];
        end
    endgenerate

    // Carry computation for upper block with carry-in = 0
    assign c4_zero = 1'b0;
    assign c5_zero = g_high[0] | (p_high[0] & c4_zero);
    assign c6_zero = g_high[1] | (p_high[1] & g_high[0]) | (p_high[1] & p_high[0] & c4_zero);
    assign c7_zero = g_high[2] | (p_high[2] & g_high[1]) | (p_high[2] & p_high[1] & g_high[0]) | (p_high[2] & p_high[1] & p_high[0] & c4_zero);
    assign c8_zero = g_high[3] | (p_high[3] & g_high[2]) | (p_high[3] & p_high[2] & g_high[1]) | (p_high[3] & p_high[2] & p_high[1] & g_high[0]) | (p_high[3] & p_high[2] & p_high[1] & p_high[0] & c4_zero);

    // Carry computation for upper block with carry-in = 1
    assign c4_one = 1'b1;
    assign c5_one = g_high[0] | (p_high[0] & c4_one);
    assign c6_one = g_high[1] | (p_high[1] & g_high[0]) | (p_high[1] & p_high[0] & c4_one);
    assign c7_one = g_high[2] | (p_high[2] & g_high[1]) | (p_high[2] & p_high[1] & g_high[0]) | (p_high[2] & p_high[1] & p_high[0] & c4_one);
    assign c8_one = g_high[3] | (p_high[3] & g_high[2]) | (p_high[3] & p_high[2] & g_high[1]) | (p_high[3] & p_high[2] & p_high[1] & g_high[0]) | (p_high[3] & p_high[2] & p_high[1] & p_high[0] & c4_one);

    // Select carries based on lower block's carry-out (c4)
    assign c4_sel = c4;
    assign c5_sel = c4 ? c5_one : c5_zero;
    assign c6_sel = c4 ? c6_one : c6_zero;
    assign c7_sel = c4 ? c7_one : c7_zero;
    assign c8_sel = c4 ? c8_one : c8_zero;

    // Sum generation for lower block
    assign sum[0] = p_low[0] ^ c0;
    assign sum[1] = p_low[1] ^ c1;
    assign sum[2] = p_low[2] ^ c2;
    assign sum[3] = p_low[3] ^ c3;

    // Sum generation for upper block using selected carries
    assign sum[4] = p_high[0] ^ c4_sel;
    assign sum[5] = p_high[1] ^ c5_sel;
    assign sum[6] = p_high[2] ^ c6_sel;
    assign sum[7] = p_high[3] ^ c7_sel;

    assign cout = c8_sel;

endmodule
