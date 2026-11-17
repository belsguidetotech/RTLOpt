module alu_64bit(
    input  [63:0] a, b,
    input  [2:0]  Oper,
    output reg [63:0] sum
);

reg c_out;

reg [63:0] add_a, add_b;
reg        add_cin;
wire [64:0] add_result = {1'b0, add_a} + {1'b0, add_b} + {64'b0, add_cin};

always @(*) begin
    add_a   = a;
    add_b   = b;
    add_cin = 1'b0;

    case (Oper)
        3'b000: begin
            add_a   = a;
            add_b   = b;
            add_cin = 1'b0;
        end
        3'b001: begin
            add_a   = a;
            add_b   = ~b;
            add_cin = 1'b1;
        end
        3'b010: begin
            add_a   = b;
            add_b   = ~a;
            add_cin = 1'b1;
        end
        default: begin
            add_a   = a;
            add_b   = b;
            add_cin = 1'b0;
        end
    endcase

    case (Oper)
        3'b000: {c_out, sum} = add_result;
        3'b001: {c_out, sum} = add_result;
        3'b010: {c_out, sum} = add_result;
        3'b011: {c_out, sum} = {1'b0, a | b};
        3'b100: {c_out, sum} = {1'b0, a & b};
        3'b101: {c_out, sum} = {1'b0, a ^ b};
        3'b110: {c_out, sum} = {1'b0, ~(a ^ b)};
        default: {c_out, sum} = 65'b0;
    endcase
end

endmodule
