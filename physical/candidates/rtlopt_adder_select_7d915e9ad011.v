module adder_select(
    input wire s,
    input wire [31:0] A, B, C, D,
    output reg [32:0] Z
);

wire [32:0] sum1;
wire [32:0] sum2;
wire [31:0] A_signed;
wire [31:0] B_signed;
wire [31:0] C_signed;
wire [31:0] D_signed;

assign A_signed = $signed(A);
assign B_signed = $signed(B);
assign C_signed = $signed(C);
assign D_signed = $signed(D);

// Compute both sums in parallel
assign sum1 = $unsigned(A) + $unsigned(B);
assign sum2 = $unsigned(C) + $unsigned(D);

// 32-bit multiplexer to select the result
assign Z = s ? sum1 : sum2;

endmodule
