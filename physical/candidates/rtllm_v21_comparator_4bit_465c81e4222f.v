module comparator_4bit(
    input [3:0] A,   // First 4-bit input operand
    input [3:0] B,   // Second 4-bit input operand
    output A_greater,
    output A_equal,
    output A_less
);

    wire [3:0] x;
    wire [3:0] lt;
    wire       ne;

    assign x  = A ^ B;
    assign lt = ~A & B;
    assign ne = |x;

    assign A_equal = ~ne;

    assign A_less = lt[3]
                  | (~x[3] & lt[2])
                  | (~x[3] & ~x[2] & lt[1])
                  | (~x[3] & ~x[2] & ~x[1] & lt[0]);

    assign A_greater = ~A_less & ne;

endmodule
