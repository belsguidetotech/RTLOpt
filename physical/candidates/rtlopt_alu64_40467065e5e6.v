module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
reg c_out;
reg [63:0] b_sel;
reg cin;

always @(*) begin
    b_sel = b;
    cin   = 1'b0;
    c_out = 1'b0;
    sum   = 64'b0;

    case(Oper)
        3'b000: begin
            b_sel = b;
            cin   = 1'b0;
            {c_out, sum} = a + b_sel + cin;
        end
        3'b001: begin
            b_sel = ~b;
            cin   = 1'b1;
            {c_out, sum} = a + b_sel + cin;
        end
        3'b010: begin
            b_sel = ~a;
            cin   = 1'b1;
            {c_out, sum} = b + b_sel + cin;
        end
        3'b011:  sum = a | b;
        3'b100:  sum = a & b;
        3'b101:  sum = a ^ b;
        3'b110:  sum = a ~^ b;
        default: sum = 64'b0;
    endcase
end
endmodule
