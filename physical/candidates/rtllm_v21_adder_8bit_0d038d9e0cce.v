module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal signals for CLA blocks
    wire [3:0] g, p;          // Generate and Propagate for bits [3:0]
    wire [3:0] g_high, p_high; // Generate and Propagate for bits [7:4]
    wire c4;                  // Carry into bit 4 (carry-out of low block)
    wire [3:0] c_low;         // Internal carries for low block (c_low[0] is carry into bit 1)
    wire [3:0] c_high;        // Internal carries for high block (c_high[0] is carry into bit 5)

    // --- Low 4-bit CLA block (bits [3:0]) ---
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_low
            assign g[i] = a[i] & b[i];
            assign p[i] = a[i] ^ b[i];
        end
    endgenerate

    // Carry computation for low block (standard CLA equations)
    assign c_low[0] = g[0] | (p[0] & cin);
    assign c_low[1] = g[1] | (p[1] & g[0]) | (p[1] & p[0] & cin);
    assign c_low[2] = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & cin);
    assign c_low[3] = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & cin);

    // Carry-out of low block (used as carry-in to high block)
    assign c4 = c_low[3];

    // --- High 4-bit CLA block (bits [7:4]) ---
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_high
            assign g_high[i] = a[i+4] & b[i+4];
            assign p_high[i] = a[i+4] ^ b[i+4];
        end
    endgenerate

    // Compute carries for high block using standard CLA recurrence with actual carry-in c4
    assign c_high[0] = g_high[0] | (p_high[0] & c4);
    assign c_high[1] = g_high[1] | (p_high[1] & c_high[0]);
    assign c_high[2] = g_high[2] | (p_high[2] & c_high[1]);
    assign c_high[3] = g_high[3] | (p_high[3] & c_high[2]);

    // Assign outputs
    assign sum[0] = p[0] ^ cin;
    assign sum[1] = p[1] ^ c_low[0];
    assign sum[2] = p[2] ^ c_low[1];
    assign sum[3] = p[3] ^ c_low[2];
    assign sum[4] = p_high[0] ^ c4;
    assign sum[5] = p_high[1] ^ c_high[0];
    assign sum[6] = p_high[2] ^ c_high[1];
    assign sum[7] = p_high[3] ^ c_high[2];

    assign cout = c_high[3];

endmodule
