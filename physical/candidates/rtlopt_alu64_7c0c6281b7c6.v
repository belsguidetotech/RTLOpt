module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);

wire [63:0] op_x;
wire [63:0] op_y;
wire        do_sub;
wire [63:0] op_y_final;
wire [64:0] add_result;

wire [63:0] or_ab;
wire [63:0] and_ab;
wire [63:0] xor_ab;
wire [63:0] xnor_ab;

assign op_x       = (Oper[1:0] == 2'b10) ? b : a;
assign op_y       = (Oper[1:0] == 2'b10) ? a : b;
assign do_sub     = (Oper[1:0] == 2'b01) | (Oper[1:0] == 2'b10);
assign op_y_final = do_sub ? ~op_y : op_y;

assign add_result = {1'b0, op_x} + {1'b0, op_y_final} + {64'b0, do_sub};

assign or_ab   = a | b;
assign and_ab  = a & b;
assign xor_ab  = a ^ b;
assign xnor_ab = ~xor_ab;

always @(*) begin
    case(Oper)
        3'b000:  sum = add_result[63:0];
        3'b001:  sum = add_result[63:0];
        3'b010:  sum = add_result[63:0];
        3'b011:  sum = or_ab;
        3'b100:  sum = and_ab;
        3'b101:  sum = xor_ab;
        3'b110:  sum = xnor_ab;
        default: sum = 64'b0;
    endcase
end

endmodule
