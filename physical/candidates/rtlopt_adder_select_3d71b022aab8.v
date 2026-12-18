module adder_select(
    input wire s,
    input wire [31:0] A, B, C, D,
    output reg [32:0] Z
);

    wire [32:0] sum1;
    wire [32:0] sum2;
    wire [32:0] result;

    // Compute both sums in parallel
    assign sum1 = $unsigned(A) + $unsigned(B);
    assign sum2 = $unsigned(C) + $unsigned(D);

    // Single 1-bit mux to select result
    assign result = s ? sum1 : sum2;

    // Assign final result
    assign Z = result;

endmodule
