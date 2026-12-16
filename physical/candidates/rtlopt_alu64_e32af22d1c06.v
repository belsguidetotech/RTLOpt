module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
    reg [63:0] b_sel, a_sel;
    reg c_in;

    always @(*) begin
        b_sel = 64'b0;
        a_sel = 64'b0;
        c_in = 1'b0;
        sum = 64'b0;

        case(Oper)
            3'b000: begin // a + b
                b_sel = b;
                a_sel = a;
                c_in = 1'b0;
                sum = a_sel + b_sel + c_in;
            end
            3'b001: begin // a - b = a + (~b + 1)
                b_sel = ~b;
                a_sel = a;
                c_in = 1'b1;
                sum = a_sel + b_sel + c_in;
            end
            3'b010: begin // b - a = b + (~a + 1)
                b_sel = ~a;
                a_sel = b;
                c_in = 1'b1;
                sum = a_sel + b_sel + c_in;
            end
            3'b011: begin // a | b
                sum = a | b;
            end
            3'b100: begin // a & b
                sum = a & b;
            end
            3'b101: begin // a ^ b
                sum = a ^ b;
            end
            3'b110: begin // a ~^ b (XNOR)
                sum = ~(a ^ b);
            end
            default: begin // 3'b111: zero
                sum = 64'b0;
            end
        endcase
    end
endmodule
