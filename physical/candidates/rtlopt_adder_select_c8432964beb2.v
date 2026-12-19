module adder_select(
    input wire s,
    input wire [31:0] A, B, C, D,
    output reg [32:0] Z
);

wire [32:0] sum1;
wire [32:0] sum2;

// Compute both sums using 32-bit CPA adders
assign sum1 = $unsigned(A) + $unsigned(B);
assign sum2 = $unsigned(C) + $unsigned(D);

// Use a 32-bit multiplexer to select the result
assign Z[31:0] = s ? sum1[31:0] : sum2[31:0];
assign Z[32] = s ? sum1[32] : sum2[32];

endmodule
