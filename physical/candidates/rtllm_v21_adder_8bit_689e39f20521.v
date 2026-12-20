module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Generate and Propagate signals for each bit
    wire [7:0] G, P;
    assign G = a & b;
    assign P = a ^ b;

    // Lower CLA block (bits [3:0])
    wire [4:0] c_lower;
    wire [3:0] G0, P0;
    assign G0 = G[3:0];
    assign P0 = P[3:0];

    assign c_lower[0] = cin;
    assign c_lower[1] = G0[0] | (P0[0] & c_lower[0]);
    assign c_lower[2] = G0[1] | (P0[1] & G0[0]) | (P0[1] & P0[0] & c_lower[0]);
    assign c_lower[3] = G0[2] | (P0[2] & G0[1]) | (P0[2] & P0[1] & G0[0]) | (P0[2] & P0[1] & P0[0] & c_lower[0]);
    assign c_lower[4] = G0[3] | (P0[3] & G0[2]) | (P0[3] & P0[2] & G0[1]) | (P0[3] & P0[2] & P0[1] & G0[0]) | (P0[3] & P0[2] & P0[1] & P0[0] & c_lower[0]);

    // Upper CLA block (bits [7:4])
    wire [4:0] c_upper;
    wire [3:0] G1, P1;
    assign G1 = G[7:4];
    assign P1 = P[7:4];

    assign c_upper[0] = cin;
    assign c_upper[1] = G1[0] | (P1[0] & c_upper[0]);
    assign c_upper[2] = G1[1] | (P1[1] & G1[0]) | (P1[1] & P1[0] & c_upper[0]);
    assign c_upper[3] = G1[2] | (P1[2] & G1[1]) | (P1[2] & P1[1] & G1[0]) | (P1[2] & P1[1] & P1[0] & c_upper[0]);
    assign c_upper[4] = G1[3] | (P1[3] & G1[2]) | (P1[3] & P1[2] & G1[1]) | (P1[3] & P1[2] & P1[1] & G1[0]) | (P1[3] & P1[2] & P1[1] & P1[0] & c_upper[0]);

    // Carry-select MUX for upper block carry-in
    wire c4;
    assign c4 = c_lower[4];

    // Select carry-in for upper block based on c4
    wire [4:0] c_final_upper;
    assign c_final_upper[0] = c4;
    assign c_final_upper[1] = G1[0] | (P1[0] & c4);
    assign c_final_upper[2] = G1[1] | (P1[1] & G1[0]) | (P1[1] & P1[0] & c4);
    assign c_final_upper[3] = G1[2] | (P1[2] & G1[1]) | (P1[2] & P1[1] & G1[0]) | (P1[2] & P1[1] & P1[0] & c4);
    assign c_final_upper[4] = G1[3] | (P1[3] & G1[2]) | (P1[3] & P1[2] & G1[1]) | (P1[3] & P1[2] & P1[1] & G1[0]) | (P1[3] & P1[2] & P1[1] & P1[0] & c4);

    // Generate sums using full adder logic: sum = Pi ^ carry_in
    assign sum[0] = P[0] ^ c_lower[0];
    assign sum[1] = P[1] ^ c_lower[1];
    assign sum[2] = P[2] ^ c_lower[2];
    assign sum[3] = P[3] ^ c_lower[3];
    assign sum[4] = P[4] ^ c_final_upper[0];
    assign sum[5] = P[5] ^ c_final_upper[1];
    assign sum[6] = P[6] ^ c_final_upper[2];
    assign sum[7] = P[7] ^ c_final_upper[3];

    // Final carry-out
    assign cout = c_final_upper[4];

endmodule
