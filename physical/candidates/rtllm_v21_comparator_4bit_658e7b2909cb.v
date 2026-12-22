module comparator_4bit(
    input [3:0] A,   // First 4-bit input operand
    input [3:0] B,   // Second 4-bit input operand
    output A_greater,
    output A_equal,
    output A_less
);

    wire [3:0] x;   // per-bit difference
    wire [3:0] l;   // per-bit less (A=0, B=1)
    wire       ne;  // A != B

    assign x  = A ^ B;
    assign l  = ~A & B;
    assign ne = |x;

    assign A_less = l[3]
                  | (~x[3] & l[2])
                  | (~x[3] & ~x[2] & l[1])
                  | (~x[3] & ~x[2] & ~x[1] & l[0]);

    assign A_equal = ~ne;

    assign A_greater = ~A_less & ne;

endmodule
