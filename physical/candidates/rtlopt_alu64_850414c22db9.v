module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);

wire [63:0] op_a, op_b;
wire        carry_in;
wire [63:0] arith_result;
wire [63:0] or_result   = a | b;
wire [63:0] and_result  = a & b;
wire [63:0] xor_result  = a ^ b;
wire [63:0] xnor_result = ~(a ^ b);

assign op_a     = Oper[1] ? b : a;
assign op_b     = (Oper[0] | Oper[1]) ? (~(Oper[1] ? a : b)) : b;
assign carry_in = Oper[0] | Oper[1];

assign arith_result = op_a + op_b + {{63{1'b0}}, carry_in};

always @(*) begin
    case(Oper)
        3'b000:  sum = arith_result;
        3'b001:  sum = arith_result;
        3'b010:  sum = arith_result;
        3'b011:  sum = or_result;
        3'b100:  sum = and_result;
        3'b101:  sum = xor_result;
        3'b110:  sum = xnor_result;
        default: sum = 64'b0;
    endcase
end

endmodule
