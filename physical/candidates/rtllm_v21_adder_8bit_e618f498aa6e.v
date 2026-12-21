module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Generate and propagate signals for lower nibble (bits 0-3)
    wire [3:0] G_low, P_low;
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_low
            assign G_low[i] = a[i] & b[i];
            assign P_low[i] = a[i] ^ b[i];
        end
    endgenerate

    // Carry lookahead logic for lower nibble
    wire [4:0] c_low;
    assign c_low[0] = cin;
    assign c_low[1] = G_low[0] | (P_low[0] & c_low[0]);
    assign c_low[2] = G_low[1] | (P_low[1] & G_low[0]) | (P_low[1] & P_low[0] & c_low[0]);
    assign c_low[3] = G_low[2] | (P_low[2] & G_low[1]) | (P_low[2] & P_low[1] & G_low[0]) | (P_low[2] & P_low[1] & P_low[0] & c_low[0]);
    assign c_low[4] = G_low[3] | (P_low[3] & G_low[2]) | (P_low[3] & P_low[2] & G_low[1]) | (P_low[3] & P_low[2] & P_low[1] & G_low[0]) | (P_low[3] & P_low[2] & P_low[1] & P_low[0] & c_low[0]);

    // Generate and propagate signals for upper nibble (bits 4-7)
    wire [3:0] G_high, P_high;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_high
            assign G_high[i] = a[i+4] & b[i+4];
            assign P_high[i] = a[i+4] ^ b[i+4];
        end
    endgenerate

    // Carry lookahead logic for upper nibble (using c_low[4] as carry-in)
    wire [4:0] c_high;
    assign c_high[0] = c_low[4];
    assign c_high[1] = G_high[0] | (P_high[0] & c_high[0]);
    assign c_high[2] = G_high[1] | (P_high[1] & G_high[0]) | (P_high[1] & P_high[0] & c_high[0]);
    assign c_high[3] = G_high[2] | (P_high[2] & G_high[1]) | (P_high[2] & P_high[1] & G_high[0]) | (P_high[2] & P_high[1] & P_high[0] & c_high[0]);
    assign c_high[4] = G_high[3] | (P_high[3] & G_high[2]) | (P_high[3] & P_high[2] & G_high[1]) | (P_high[3] & P_high[2] & P_high[1] & G_high[0]) | (P_high[3] & P_high[2] & P_high[1] & P_high[0] & c_high[0]);

    // Compute sums for lower nibble
    assign sum[0] = P_low[0] ^ c_low[0];
    assign sum[1] = P_low[1] ^ c_low[1];
    assign sum[2] = P_low[2] ^ c_low[2];
    assign sum[3] = P_low[3] ^ c_low[3];

    // Compute sums for upper nibble using carry-select (c_low[4] as select)
    assign sum[4] = P_high[0] ^ (c_high[0] & c_low[4]) ^ (~c_low[4] & c_high[0]);
    assign sum[5] = P_high[1] ^ (c_high[1] & c_low[4]) ^ (~c_low[4] & c_high[1]);
    assign sum[6] = P_high[2] ^ (c_high[2] & c_low[4]) ^ (~c_low[4] & c_high[2]);
    assign sum[7] = P_high[3] ^ (c_high[3] & c_low[4]) ^ (~c_low[4] & c_high[3]);

    // Final carry-out
    assign cout = c_high[4];

endmodule
