module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
    // Precompute inverted operands and incremented operands
    wire [63:0] a_inv = ~a;
    wire [63:0] b_inv = ~b;
    wire [63:0] a_inc = a + 1;
    wire [63:0] b_inc = b + 1;

    // Dedicated adder paths
    wire [63:0] add_ab;      // a + b
    wire [63:0] sub_ab;      // a - b = a + (~b + 1)
    wire [63:0] sub_ba;      // b - a = b + (~a + 1)

    // Compute all three arithmetic results in parallel
    assign add_ab = a + b;
    assign sub_ab = a + b_inv + 1'b1;
    assign sub_ba = b + a_inv + 1'b1;

    // Select result based on operation
    always @(*) begin
        case(Oper)
            3'b000: sum = add_ab;
            3'b001: sum = sub_ab;
            3'b010: sum = sub_ba;
            3'b011: sum = a | b;
            3'b100: sum = a & b;
            3'b101: sum = a ^ b;
            3'b110: sum = ~(a ^ b);
            3'b111: sum = 64'b0;
            default: sum = 64'b0;
        endcase
    end
endmodule
