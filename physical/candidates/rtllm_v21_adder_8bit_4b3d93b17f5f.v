module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Generate and propagate signals for lower 4 bits (bits 3:0)
    wire [3:0] g_low, p_low;
    wire c4_gen, c4_prop;
    wire [3:0] c_low;

    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_low
            assign g_low[i] = a[i] & b[i];
            assign p_low[i] = a[i] ^ b[i];
        end
    endgenerate

    // Carry logic for lower block (4-bit CLA)
    assign c_low[0] = cin;
    assign c_low[1] = g_low[0] | (p_low[0] & c_low[0]);
    assign c_low[2] = g_low[1] | (p_low[1] & g_low[0]) | (p_low[1] & p_low[0] & c_low[0]);
    assign c_low[3] = g_low[2] | (p_low[2] & g_low[1]) | (p_low[2] & p_low[1] & g_low[0]) | (p_low[2] & p_low[1] & p_low[0] & c_low[0]);
    assign c4_gen = g_low[3] | (p_low[3] & g_low[2]) | (p_low[3] & p_low[2] & g_low[1]) | (p_low[3] & p_low[2] & p_low[1] & g_low[0]);
    assign c4_prop = p_low[3] & p_low[2] & p_low[1] & p_low[0];

    // Generate and propagate signals for upper 4 bits (bits 7:4)
    wire [3:0] g_high, p_high;
    wire c8_gen, c8_prop;
    wire [3:0] c_high;

    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_high
            assign g_high[i] = a[i+4] & b[i+4];
            assign p_high[i] = a[i+4] ^ b[i+4];
        end
    endgenerate

    // Carry logic for upper block (4-bit CLA)
    assign c_high[0] = c4_gen | (c4_prop & cin);
    assign c_high[1] = g_high[0] | (p_high[0] & c_high[0]);
    assign c_high[2] = g_high[1] | (p_high[1] & g_high[0]) | (p_high[1] & p_high[0] & c_high[0]);
    assign c_high[3] = g_high[2] | (p_high[2] & g_high[1]) | (p_high[2] & p_high[1] & g_high[0]) | (p_high[2] & p_high[1] & p_high[0] & c_high[0]);
    assign c8_gen = g_high[3] | (p_high[3] & g_high[2]) | (p_high[3] & p_high[2] & g_high[1]) | (p_high[3] & p_high[2] & p_high[1] & g_high[0]);
    assign c8_prop = p_high[3] & p_high[2] & p_high[1] & p_high[0];

    // Compute sums for lower block
    assign sum[0] = p_low[0] ^ c_low[0];
    assign sum[1] = p_low[1] ^ c_low[1];
    assign sum[2] = p_low[2] ^ c_low[2];
    assign sum[3] = p_low[3] ^ c_low[3];

    // Compute sums for upper block
    assign sum[4] = p_high[0] ^ c_high[0];
    assign sum[5] = p_high[1] ^ c_high[1];
    assign sum[6] = p_high[2] ^ c_high[2];
    assign sum[7] = p_high[3] ^ c_high[3];

    // Final carry-out
    assign cout = c8_gen | (c8_prop & (c4_gen | (c4_prop & cin)));

endmodule
