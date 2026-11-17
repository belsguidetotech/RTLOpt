module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
reg c_out;

wire [63:0] xor_ab = a ^ b;

always @(*) begin
    case(Oper)
        3'b000:  {c_out, sum} = a + b;
        3'b001:  {c_out, sum} = a - b;
        3'b010:  {c_out, sum} = b - a;
        3'b011:  {c_out, sum} = {1'b0, a | b};
        3'b100:  {c_out, sum} = {1'b0, a & b};
        3'b101:  {c_out, sum} = {1'b0, xor_ab};
        3'b110:  {c_out, sum} = {1'b0, ~xor_ab};
        default: {c_out, sum} = 65'b0;
    endcase
end
endmodule
