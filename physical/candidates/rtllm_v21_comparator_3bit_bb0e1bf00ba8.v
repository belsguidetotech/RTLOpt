module comparator_3bit (
    input [2:0] A,
    input [2:0] B,
    output A_greater,
    output A_equal,
    output A_less
);

    wire [2:0] x;
    wire gt0;
    wire gt1;
    wire gt2;
    wire lt0;
    wire lt1;
    wire lt2;

    assign x = A ^ B;

    assign gt0 = A[0] & ~B[0];
    assign gt1 = x[1] ? A[1] : gt0;
    assign gt2 = x[2] ? A[2] : gt1;

    assign lt0 = ~A[0] & B[0];
    assign lt1 = x[1] ? B[1] : lt0;
    assign lt2 = x[2] ? B[2] : lt1;

    assign A_greater = gt2;
    assign A_less    = lt2;
    assign A_equal   = ~(x[2] | x[1] | x[0]);

endmodule
