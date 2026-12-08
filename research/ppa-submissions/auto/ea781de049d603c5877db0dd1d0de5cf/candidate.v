module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
reg c_out;
always @(*) begin
    case(Oper)
        3'b000: begin
            {c_out,sum} = a + b;
        end
        3'b001: begin
            {c_out,sum} = a + (~b + 1);
        end
        3'b010: begin
            {c_out,sum} = b + (~a + 1);
        end
        3'b011: begin
            sum = a | b;
            c_out = 1'b0;
        end
        3'b100: begin
            sum = a & b;
            c_out = 1'b0;
        end
        3'b101: begin
            sum = a ^ b;
            c_out = 1'b0;
        end
        3'b110: begin
            sum = a ~^ b;
            c_out = 1'b0;
        end
        default: begin
            sum = 64'b0;
            c_out = 1'b0;
        end
    endcase
end
endmodule
