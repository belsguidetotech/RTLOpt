module comparator_3bit (
    input [2:0] A,
    input [2:0] B,
    output A_greater,
    output A_equal,
    output A_less
);

    wire eq_bit2, eq_bit1, eq_bit0;
    wire gt_bit2, lt_bit2;
    wire gt_bit1, lt_bit1;
    wire gt_bit0, lt_bit0;

    // Equality checks for each bit
    assign eq_bit2 = (A[2] == B[2]);
    assign eq_bit1 = (A[1] == B[1]);
    assign eq_bit0 = (A[0] == B[0]);

    // Greater/less checks for MSB first
    assign gt_bit2 = (A[2] & ~B[2]);
    assign lt_bit2 = (~A[2] & B[2]);

    // If MSB equal, check next bit
    assign gt_bit1 = eq_bit2 & (A[1] & ~B[1]);
    assign lt_bit1 = eq_bit2 & (~A[1] & B[1]);

    // If MSB and next bit equal, check LSB
    assign gt_bit0 = eq_bit2 & eq_bit1 & (A[0] & ~B[0]);
    assign lt_bit0 = eq_bit2 & eq_bit1 & (~A[0] & B[0]);

    // Final outputs using priority encoding
    assign A_greater = gt_bit2 | gt_bit1 | gt_bit0;
    assign A_equal = eq_bit2 & eq_bit1 & eq_bit0;
    assign A_less = lt_bit2 | lt_bit1 | lt_bit0;

endmodule
