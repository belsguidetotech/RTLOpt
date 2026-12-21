module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Generate and Propagate signals for each bit
    wire [7:0] G, P;
    assign G = a & b;
    assign P = a ^ b;

    // Carry-lookahead logic for lower block (bits [3:0])
    wire c0, c1, c2, c3, c4_lower;
    assign c0 = cin;
    assign c1 = G[0] | (P[0] & c0);
    assign c2 = G[1] | (P[1] & G[0]) | (P[1] & P[0] & c0);
    assign c3 = G[2] | (P[2] & G[1]) | (P[2] & P[1] & G[0]) | (P[2] & P[1] & P[0] & c0);
    assign c4_lower = G[3] | (P[3] & G[2]) | (P[3] & P[2] & G[1]) | (P[3] & P[2] & P[1] & G[0]) | (P[3] & P[2] & P[1] & P[0] & c0);

    // Carry-lookahead logic for upper block (bits [7:4])
    // Two versions: one assuming c4=0, one assuming c4=1
    wire c4_0, c4_1;
    assign c4_0 = c4_lower; // This is the actual computed c4
    assign c4_1 = 1'b1;     // Hypothetical carry-in for upper block if c4 were 1

    // Compute carries for upper block assuming c4=0
    wire c4_assume_0, c5_assume_0, c6_assume_0, c7_assume_0, c8_assume_0;
    assign c4_assume_0 = c4_0;
    assign c5_assume_0 = G[4] | (P[4] & c4_assume_0);
    assign c6_assume_0 = G[5] | (P[5] & G[4]) | (P[5] & P[4] & c4_assume_0);
    assign c7_assume_0 = G[6] | (P[6] & G[5]) | (P[6] & P[5] & G[4]) | (P[6] & P[5] & P[4] & c4_assume_0);
    assign c8_assume_0 = G[7] | (P[7] & G[6]) | (P[7] & P[6] & G[5]) | (P[7] & P[6] & P[5] & G[4]) | (P[7] & P[6] & P[5] & P[4] & c4_assume_0);

    // Compute carries for upper block assuming c4=1
    wire c4_assume_1, c5_assume_1, c6_assume_1, c7_assume_1, c8_assume_1;
    assign c4_assume_1 = c4_1;
    assign c5_assume_1 = G[4] | (P[4] & c4_assume_1);
    assign c6_assume_1 = G[5] | (P[5] & G[4]) | (P[5] & P[4] & c4_assume_1);
    assign c7_assume_1 = G[6] | (P[6] & G[5]) | (P[6] & P[5] & G[4]) | (P[6] & P[5] & P[4] & c4_assume_1);
    assign c8_assume_1 = G[7] | (P[7] & G[6]) | (P[7] & P[6] & G[5]) | (P[7] & P[6] & P[5] & G[4]) | (P[7] & P[6] & P[5] & P[4] & c4_assume_1);

    // Select actual carries using c4_0 (which is the computed c4)
    wire c5, c6, c7, cout_val;
    assign c5 = c4_0 ? c5_assume_1 : c5_assume_0;
    assign c6 = c4_0 ? c6_assume_1 : c6_assume_0;
    assign c7 = c4_0 ? c7_assume_1 : c7_assume_0;
    assign cout_val = c4_0 ? c8_assume_1 : c8_assume_0;

    // Compute sums for lower block
    wire [3:0] sum_lower;
    assign sum_lower[0] = P[0] ^ c0;
    assign sum_lower[1] = P[1] ^ c1;
    assign sum_lower[2] = P[2] ^ c2;
    assign sum_lower[3] = P[3] ^ c3;

    // Compute sums for upper block (two versions)
    wire [3:0] sum_upper_0, sum_upper_1;
    assign sum_upper_0[0] = P[4] ^ c4_assume_0;
    assign sum_upper_0[1] = P[5] ^ c5_assume_0;
    assign sum_upper_0[2] = P[6] ^ c6_assume_0;
    assign sum_upper_0[3] = P[7] ^ c7_assume_0;

    assign sum_upper_1[0] = P[4] ^ c4_assume_1;
    assign sum_upper_1[1] = P[5] ^ c5_assume_1;
    assign sum_upper_1[2] = P[6] ^ c6_assume_1;
    assign sum_upper_1[3] = P[7] ^ c7_assume_1;

    // Select upper sum using c4_0
    wire [3:0] sum_upper;
    assign sum_upper = c4_0 ? sum_upper_1 : sum_upper_0;

    // Final outputs
    assign sum = {sum_upper, sum_lower};
    assign cout = cout_val;

endmodule
