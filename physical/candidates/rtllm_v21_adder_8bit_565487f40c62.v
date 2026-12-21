module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout
);

    // Lower 4-bit RCA (for cin=0 and cin=1)
    wire [3:0] sum0_low, sum1_low;
    wire c0_0, c0_1, c0_2, c0_3, c0_4;
    wire c1_0, c1_1, c1_2, c1_3, c1_4;

    // Carry-select group 0 (lower 4 bits) with cin=0
    assign c0_0 = 1'b0;
    full_adder FA0_0 (.a(a[0]), .b(b[0]), .cin(c0_0), .sum(sum0_low[0]), .cout(c0_1));
    full_adder FA0_1 (.a(a[1]), .b(b[1]), .cin(c0_1), .sum(sum0_low[1]), .cout(c0_2));
    full_adder FA0_2 (.a(a[2]), .b(b[2]), .cin(c0_2), .sum(sum0_low[2]), .cout(c0_3));
    full_adder FA0_3 (.a(a[3]), .b(b[3]), .cin(c0_3), .sum(sum0_low[3]), .cout(c0_4));

    // Carry-select group 0 (lower 4 bits) with cin=1
    assign c1_0 = 1'b1;
    full_adder FA1_0 (.a(a[0]), .b(b[0]), .cin(c1_0), .sum(sum1_low[0]), .cout(c1_1));
    full_adder FA1_1 (.a(a[1]), .b(b[1]), .cin(c1_1), .sum(sum1_low[1]), .cout(c1_2));
    full_adder FA1_2 (.a(a[2]), .b(b[2]), .cin(c1_2), .sum(sum1_low[2]), .cout(c1_3));
    full_adder FA1_3 (.a(a[3]), .b(b[3]), .cin(c1_3), .sum(sum1_low[3]), .cout(c1_4));

    // Upper 4-bit RCA (for cin=0 and cin=1)
    wire [3:0] sum0_up, sum1_up;
    wire c0_4_to_5, c0_5, c0_6, c0_7, c0_8;
    wire c1_4_to_5, c1_5, c1_6, c1_7, c1_8;

    // Carry-select group 1 (upper 4 bits) with cin=0 (propagated from lower RCA with cin=0)
    assign c0_4_to_5 = c0_4;
    full_adder FA0_4 (.a(a[4]), .b(b[4]), .cin(c0_4_to_5), .sum(sum0_up[0]), .cout(c0_5));
    full_adder FA0_5 (.a(a[5]), .b(b[5]), .cin(c0_5), .sum(sum0_up[1]), .cout(c0_6));
    full_adder FA0_6 (.a(a[6]), .b(b[6]), .cin(c0_6), .sum(sum0_up[2]), .cout(c0_7));
    full_adder FA0_7 (.a(a[7]), .b(b[7]), .cin(c0_7), .sum(sum0_up[3]), .cout(c0_8));

    // Carry-select group 1 (upper 4 bits) with cin=1 (propagated from lower RCA with cin=1)
    assign c1_4_to_5 = c1_4;
    full_adder FA1_4 (.a(a[4]), .b(b[4]), .cin(c1_4_to_5), .sum(sum1_up[0]), .cout(c1_5));
    full_adder FA1_5 (.a(a[5]), .b(b[5]), .cin(c1_5), .sum(sum1_up[1]), .cout(c1_6));
    full_adder FA1_6 (.a(a[6]), .b(b[6]), .cin(c1_6), .sum(sum1_up[2]), .cout(c1_7));
    full_adder FA1_7 (.a(a[7]), .b(b[7]), .cin(c1_7), .sum(sum1_up[3]), .cout(c1_8));

    // Select lower 4 bits using original cin
    assign sum[0] = (cin == 1'b0) ? sum0_low[0] : sum1_low[0];
    assign sum[1] = (cin == 1'b0) ? sum0_low[1] : sum1_low[1];
    assign sum[2] = (cin == 1'b0) ? sum0_low[2] : sum1_low[2];
    assign sum[3] = (cin == 1'b0) ? sum0_low[3] : sum1_low[3];

    // Select upper 4 bits using original cin
    assign sum[4] = (cin == 1'b0) ? sum0_up[0] : sum1_up[0];
    assign sum[5] = (cin == 1'b0) ? sum0_up[1] : sum1_up[1];
    assign sum[6] = (cin == 1'b0) ? sum0_up[2] : sum1_up[2];
    assign sum[7] = (cin == 1'b0) ? sum0_up[3] : sum1_up[3];

    // Select final carry-out using original cin
    assign cout = (cin == 1'b0) ? c0_8 : c1_8;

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
