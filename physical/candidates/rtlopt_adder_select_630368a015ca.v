module adder_select(
    input wire s,
    input wire [31:0] A, B, C, D,
    output reg [32:0] Z
);

wire [32:0] sum1;
wire [32:0] sum2;

// Compute both sums using a single 33-bit CPA adder with configurable inputs
assign sum1 = $unsigned({1'b0, A}) + $unsigned({1'b0, B});
assign sum2 = $unsigned({1'b0, C}) + $unsigned({1'b0, D});

// Use a 33-bit multiplexer to select the result
assign Z = s ? sum1 : sum2;

endmodule
