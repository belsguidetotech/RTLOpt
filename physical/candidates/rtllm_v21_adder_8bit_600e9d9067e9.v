module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout
);

    // Lower 4-bit block (bits 0-3): 4-bit CLA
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

    // Upper 4-bit block (bits 4-7): Ripple-carry chain using c4 as carry-in
    wire [3:0] g_high, p_high;
    wire c5, c6, c7, c8;

    genvar i_high;
    generate
        for (i_high = 0; i_high < 4; i_high = i_high + 1) begin : gen_g_high
            assign g_high[i_high] = a[4 + i_high] & b[4 + i_high];
            assign p_high[i_high] = a[4 + i_high] ^ b[4 + i_high];
        end
    endgenerate

    // Carry propagation for upper block starting from c4
    assign c5 = g_high[0] | (p_high[0] & c4);
    assign c6 = g_high[1] | (p_high[1] & c5);
    assign c7 = g_high[2] | (p_high[2] & c6);
    assign c8 = g_high[3] | (p_high[3] & c7);

    // Sum generation for lower block
    assign sum[0] = p_low[0] ^ c0;
    assign sum[1] = p_low[1] ^ c1;
    assign sum[2] = p_low[2] ^ c2;
    assign sum[3] = p_low[3] ^ c3;

    // Sum generation for upper block using ripple carries
    assign sum[4] = p_high[0] ^ c4;
    assign sum[5] = p_high[1] ^ c5;
    assign sum[6] = p_high[2] ^ c6;
    assign sum[7] = p_high[3] ^ c7;

    assign cout = c8;

endmodule
