module alu_64bit(
    input  [63:0] a, b,
    input  [2:0]  Oper,
    output reg [63:0] sum
);
    reg c_out;

    wire [63:0] op_A = Oper[1] ? b : a;
    wire [63:0] op_B = Oper[1] ? a : b;
    wire [63:0] op_B_adj = (Oper[0] | Oper[1]) ? ~op_B : op_B;
    wire        cin    = Oper[0] | Oper[1];
    wire [64:0] arith_result = {1'b0, op_A} + {1'b0, op_B_adj} + {64'b0, cin};

    always @(*) begin
        case(Oper)
            3'b000,
            3'b001,
            3'b010: {c_out, sum} = arith_result;
            3'b011: {c_out, sum} = {1'b0, a | b};
            3'b100: {c_out, sum} = {1'b0, a & b};
            3'b101: {c_out, sum} = {1'b0, a ^ b};
            3'b110: {c_out, sum} = {1'b0, ~(a ^ b)};
            default:{c_out, sum} = 65'b0;
        endcase
    end
endmodule
