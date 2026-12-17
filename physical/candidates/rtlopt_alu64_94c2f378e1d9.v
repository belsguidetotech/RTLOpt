module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);

reg c_out;

wire [63:0] add_a, add_b;
wire        do_sub;
wire [64:0] arith_result;

assign do_sub      = Oper[0] | Oper[1];
assign add_a       = (Oper == 3'b010) ? b : a;
assign add_b       = (Oper == 3'b010) ? a : b;
assign arith_result = do_sub ? ({1'b0, add_a} - {1'b0, add_b})
                              : ({1'b0, add_a} + {1'b0, add_b});

wire [63:0] xor_result;
assign xor_result = a ^ b;

always @(*) begin
    case(Oper)
        3'b000:  {c_out, sum} = arith_result;
        3'b001:  {c_out, sum} = arith_result;
        3'b010:  {c_out, sum} = arith_result;
        3'b011:  {c_out, sum} = {1'b0, a | b};
        3'b100:  {c_out, sum} = {1'b0, a & b};
        3'b101:  {c_out, sum} = {1'b0, xor_result};
        3'b110:  {c_out, sum} = {1'b0, ~xor_result};
        default: {c_out, sum} = 65'b0;
    endcase
end

endmodule
