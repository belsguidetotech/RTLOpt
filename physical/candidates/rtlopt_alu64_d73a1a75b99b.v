module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);

    wire [63:0] add_result  = a + b;
    wire [63:0] sub_ab      = a - b;
    wire [63:0] sub_ba      = b - a;
    wire [63:0] or_result   = a | b;
    wire [63:0] and_result  = a & b;
    wire [63:0] xor_result  = a ^ b;
    wire [63:0] xnor_result = a ~^ b;

    always @(*) begin
        case(Oper)
            3'b000:  sum = add_result;
            3'b001:  sum = sub_ab;
            3'b010:  sum = sub_ba;
            3'b011:  sum = or_result;
            3'b100:  sum = and_result;
            3'b101:  sum = xor_result;
            3'b110:  sum = xnor_result;
            default: sum = 64'b0;
        endcase
    end

endmodule
