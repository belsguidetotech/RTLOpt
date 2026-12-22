module comparator_3bit (
    input [2:0] A,
    input [2:0] B,
    output A_greater,
    output A_equal,
    output A_less
);

    wire [2:0] e;
    wire [2:0] g;
    wire [2:0] l;

    assign e = ~(A ^ B);
    assign g = A & ~B;
    assign l = ~A & B;

    assign A_greater = g[2] | (e[2] & g[1]) | (e[2] & e[1] & g[0]);
    assign A_equal   = e[2] & e[1] & e[0];
    assign A_less    = l[2] | (e[2] & l[1]) | (e[2] & e[1] & l[0]);

endmodule
