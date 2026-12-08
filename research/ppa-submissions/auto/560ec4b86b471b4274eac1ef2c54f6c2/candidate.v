module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
    reg c_out;
    reg [63:0] b_inverted;
    reg carry_in;

    // Precompute two's complement operand for subtraction
    assign b_inverted = ~b;

    always @(*) begin
        case(Oper)
            3'b000: begin // a + b
                {c_out,sum} = a + b;
                carry_in = 1'b0;
            end
            3'b001: begin // a - b = a + ~b + 1
                {c_out,sum} = a + b_inverted + 1'b1;
                carry_in = 1'b1;
            end
            3'b010: begin // b - a = b + ~a + 1
                {c_out,sum} = b + (~a) + 1'b1;
                carry_in = 1'b1;
            end
            3'b011: sum = a | b;
            3'b100: sum = a & b;
            3'b101: sum = a ^ b;
            3'b110: sum = ~(a ^ b);
            3'b111: sum = 64'b0;
            default: sum = 64'b0;
        endcase
    end
endmodule
