module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
reg c_out;

wire [63:0] op_a, op_b_raw, op_b;
wire        cin;
wire [63:0] add_result;

assign op_a     = Oper[1] ? b : a;
assign op_b_raw = Oper[1] ? a : b;
assign op_b     = (Oper[0] | Oper[1]) ? ~op_b_raw : op_b_raw;
assign cin      = Oper[0] | Oper[1];

wire [64:0] add_full;
assign add_full  = {1'b0, op_a} + {1'b0, op_b} + {64'b0, cin};
assign add_result = add_full[63:0];

wire [63:0] xor_ab  = a ^ b;
wire [63:0] xnor_ab = ~xor_ab;

always @(*) begin
    case(Oper)
        3'b000:  sum = add_result;
        3'b001:  sum = add_result;
        3'b010:  sum = add_result;
        3'b011:  sum = a | b;
        3'b100:  sum = a & b;
        3'b101:  sum = xor_ab;
        3'b110:  sum = xnor_ab;
        default: sum = 64'b0;
    endcase
end

always @(*) begin
    c_out = add_full[64];
end

endmodule
