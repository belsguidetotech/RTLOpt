module verified_adder_8bit(
    input [7:0] a,
    input [7:0] b,
    input cin,
    output [7:0] sum,
    output cout
);

    // Compute propagate and generate signals for each bit
    wire [7:0] p, g;
    assign p = a ^ b;
    assign g = a & b;

    // Compute carries for lower 4 bits (ripple carry)
    wire c0, c1, c2, c3, c4;
    assign c0 = cin;
    assign c1 = g[0] | (p[0] & c0);
    assign c2 = g[1] | (p[1] & c1);
    assign c3 = g[2] | (p[2] & c2);
    assign c4 = g[3] | (p[3] & c3);

    // Compute skip condition for lower 4 bits (all propagate)
    wire skip_low;
    assign skip_low = p[0] & p[1] & p[2] & p[3];

    // Compute skip carry into upper half
    wire skip_carry;
    assign skip_carry = cin & skip_low;

    // Compute carries for upper 4 bits with two paths: ripple and skip
    wire c4_ripple, c5, c6, c7, c8;
    wire c4_skip, c5_skip, c6_skip, c7_skip, c8_skip;
    wire [3:0] sum_ripple, sum_skip;

    // Ripple path (carry from lower half)
    assign c4_ripple = c4;
    assign c5 = g[4] | (p[4] & c4_ripple);
    assign c6 = g[5] | (p[5] & c5);
    assign c7 = g[6] | (p[6] & c6);
    assign c8 = g[7] | (p[7] & c7);

    assign sum_ripple[0] = p[4] ^ c4_ripple;
    assign sum_ripple[1] = p[5] ^ c5;
    assign sum_ripple[2] = p[6] ^ c6;
    assign sum_ripple[3] = p[7] ^ c7;

    // Skip path (carry bypassed from cin via skip condition)
    assign c4_skip = skip_carry;
    assign c5_skip = g[4] | (p[4] & c4_skip);
    assign c6_skip = g[5] | (p[5] & c5_skip);
    assign c7_skip = g[6] | (p[6] & c6_skip);
    assign c8_skip = g[7] | (p[7] & c7_skip);

    assign sum_skip[0] = p[4] ^ c4_skip;
    assign sum_skip[1] = p[5] ^ c5_skip;
    assign sum_skip[2] = p[6] ^ c6_skip;
    assign sum_skip[3] = p[7] ^ c7_skip;

    // Select upper sum and carry-out based on skip condition
    assign sum[4] = skip_low ? sum_skip[0] : sum_ripple[0];
    assign sum[5] = skip_low ? sum_skip[1] : sum_ripple[1];
    assign sum[6] = skip_low ? sum_skip[2] : sum_ripple[2];
    assign sum[7] = skip_low ? sum_skip[3] : sum_ripple[3];
    assign cout = skip_low ? c8_skip : c8;

    // Compute lower sum directly using computed carries
    assign sum[0] = p[0] ^ c0;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;

endmodule

module full_adder (
    input a,
    input b,
    input cin,
    output sum,
    output cout
);
    assign {cout, sum} = a + b + cin;
endmodule
