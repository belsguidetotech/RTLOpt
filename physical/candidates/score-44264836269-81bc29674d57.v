module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
    // Pre-compute bitwise results
    wire [63:0] or_ab   = a | b;
    wire [63:0] and_ab  = a & b;
    wire [63:0] xor_ab  = a ^ b;
    wire [63:0] xnor_ab = ~xor_ab;

    // Shared adder/subtractor:
    // Oper 000: a + b   -> op_a=a, op_b=b,  cin=0
    // Oper 001: a - b   -> op_a=a, op_b=~b, cin=1
    // Oper 010: b - a   -> op_a=b, op_b=~a, cin=1
    wire sub  = Oper[0] | Oper[1];
    wire swap = Oper[1] & ~Oper[0];

    wire [63:0] op_a   = swap ? b : a;
    wire [63:0] op_b_n = swap ? a : b;
    wire [63:0] op_b   = sub ? ~op_b_n : op_b_n;

    wire [64:0] arith = {1'b0, op_a} + {1'b0, op_b} + {64'b0, sub};

    always @(*) begin
        case(Oper)
            3'b000:  sum = arith[63:0];
            3'b001:  sum = arith[63:0];
            3'b010:  sum = arith[63:0];
            3'b011:  sum = or_ab;
            3'b100:  sum = and_ab;
            3'b101:  sum = xor_ab;
            3'b110:  sum = xnor_ab;
            default: sum = 64'b0;
        endcase
    end
endmodule
