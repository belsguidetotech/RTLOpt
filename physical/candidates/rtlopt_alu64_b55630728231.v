module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);

wire [63:0] op_a, op_b;
wire        cin;
wire [63:0] arith_sum;
wire [64:0] arith_full;

assign op_a = Oper[1] ? b : a;
assign op_b = Oper[0] ? ~b :
              Oper[1] ? ~a :
                         b;
assign cin  = Oper[0] | Oper[1];

assign arith_full = {1'b0, op_a} + {1'b0, op_b} + {64'b0, cin};
assign arith_sum  = arith_full[63:0];

always @(*) begin
    case(Oper)
        3'b000:  sum = arith_sum;
        3'b001:  sum = arith_sum;
        3'b010:  sum = arith_sum;
        3'b011:  sum = a | b;
        3'b100:  sum = a & b;
        3'b101:  sum = a ^ b;
        3'b110:  sum = ~(a ^ b);
        default: sum = 64'b0;
    endcase
end

endmodule
