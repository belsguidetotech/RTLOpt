module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry signals for CLA blocks
    wire [3:0] sum_low, sum_high;
    wire [3:0] p_low, g_low, p_high, g_high;
    wire c0, c4, c8;

    // Group propagate and generate for 4-bit CLA blocks
    // p[i] = a[i] ^ b[i], g[i] = a[i] & b[i]
    assign p_low[0] = a[0] ^ b[0];
    assign p_low[1] = a[1] ^ b[1];
    assign p_low[2] = a[2] ^ b[2];
    assign p_low[3] = a[3] ^ b[3];
    assign g_low[0] = a[0] & b[0];
    assign g_low[1] = a[1] & b[1];
    assign g_low[2] = a[2] & b[2];
    assign g_low[3] = a[3] & b[3];

    assign p_high[0] = a[4] ^ b[4];
    assign p_high[1] = a[5] ^ b[5];
    assign p_high[2] = a[6] ^ b[6];
    assign p_high[3] = a[7] ^ b[7];
    assign g_high[0] = a[4] & b[4];
    assign g_high[1] = a[5] & b[5];
    assign g_high[2] = a[6] & b[6];
    assign g_high[3] = a[7] & b[7];

    // Compute carry signals for low CLA block (bits [3:0])
    // c0 = cin
    // c1 = g0 + p0*c0
    // c2 = g1 + p1*g0 + p1*p0*c0
    // c3 = g2 + p2*g1 + p2*p1*g0 + p2*p1*p0*c0
    // c4 = g3 + p3*g2 + p3*p2*g1 + p3*p2*p1*g0 + p3*p2*p1*p0*c0
    wire c1, c2, c3;
    assign c0 = cin;
    assign c1 = g_low[0] | (p_low[0] & c0);
    assign c2 = g_low[1] | (p_low[1] & g_low[0]) | (p_low[1] & p_low[0] & c0);
    assign c3 = g_low[2] | (p_low[2] & g_low[1]) | (p_low[2] & p_low[1] & g_low[0]) | (p_low[2] & p_low[1] & p_low[0] & c0);
    assign c4 = g_low[3] | (p_low[3] & g_low[2]) | (p_low[3] & p_low[2] & g_low[1]) | (p_low[3] & p_low[2] & p_low[1] & g_low[0]) | (p_low[3] & p_low[2] & p_low[1] & p_low[0] & c0);

    // Compute carry for high CLA block using carry-select logic
    // c5 = g_high[0] + p_high[0]*c4
    // c6 = g_high[1] + p_high[1]*g_high[0] + p_high[1]*p_high[0]*c4
    // c7 = g_high[2] + p_high[2]*g_high[1] + p_high[2]*p_high[1]*g_high[0] + p_high[2]*p_high[1]*p_high[0]*c4
    // c8 = g_high[3] + p_high[3]*g_high[2] + p_high[3]*p_high[2]*g_high[1] + p_high[3]*p_high[2]*p_high[1]*g_high[0] + p_high[3]*p_high[2]*p_high[1]*p_high[0]*c4
    wire c5, c6, c7;
    assign c5 = g_high[0] | (p_high[0] & c4);
    assign c6 = g_high[1] | (p_high[1] & g_high[0]) | (p_high[1] & p_high[0] & c4);
    assign c7 = g_high[2] | (p_high[2] & g_high[1]) | (p_high[2] & p_high[1] & g_high[0]) | (p_high[2] & p_high[1] & p_high[0] & c4);
    assign c8 = g_high[3] | (p_high[3] & g_high[2]) | (p_high[3] & p_high[2] & g_high[1]) | (p_high[3] & p_high[2] & p_high[1] & g_high[0]) | (p_high[3] & p_high[2] & p_high[1] & p_high[0] & c4);

    // Compute sums using carry signals
    assign sum_low[0] = p_low[0] ^ c0;
    assign sum_low[1] = p_low[1] ^ c1;
    assign sum_low[2] = p_low[2] ^ c2;
    assign sum_low[3] = p_low[3] ^ c3;

    assign sum_high[0] = p_high[0] ^ c4;
    assign sum_high[1] = p_high[1] ^ c5;
    assign sum_high[2] = p_high[2] ^ c6;
    assign sum_high[3] = p_high[3] ^ c7;

    assign sum = {sum_high, sum_low};
    assign cout = c8;

endmodule
