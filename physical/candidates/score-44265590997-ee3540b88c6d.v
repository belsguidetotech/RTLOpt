module alu_64bit(
    input  [63:0] a, b,
    input  [2:0]  Oper,
    output reg [63:0] sum
);

    wire [63:0] add_a, add_b;
    wire        add_cin;
    wire [63:0] add_result;

    assign add_a   = Oper[1] ? b : a;
    assign add_b   = (Oper[1] | Oper[0]) ? ~(Oper[1] ? a : b) : b;
    assign add_cin = Oper[0] | Oper[1];

    assign add_result = add_a + add_b + {{63{1'b0}}, add_cin};

    always @(*) begin
        case(Oper)
            3'b000:  sum = add_result;
            3'b001:  sum = add_result;
            3'b010:  sum = add_result;
            3'b011:  sum = a | b;
            3'b100:  sum = a & b;
            3'b101:  sum = a ^ b;
            3'b110:  sum = ~(a ^ b);
            default: sum = 64'b0;
        endcase
    end

endmodule
