module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);

    wire        arith_sel  = Oper[0] | Oper[1];
    wire        swap_sel   = Oper[1] & ~Oper[0];
    wire [63:0] add_a      = swap_sel ? b : a;
    wire [63:0] add_b_raw  = swap_sel ? a : b;
    wire [63:0] add_b      = arith_sel ? ~add_b_raw : add_b_raw;
    wire        cin        = arith_sel;
    wire [64:0] arith_full = {1'b0, add_a} + {1'b0, add_b} + {{64{1'b0}}, cin};
    wire [63:0] arith_out  = arith_full[63:0];

    wire [63:0] or_out   = a | b;
    wire [63:0] and_out  = a & b;
    wire [63:0] xor_out  = a ^ b;
    wire [63:0] xnor_out = ~(a ^ b);

    always @(*) begin
        case(Oper)
            3'b000:  sum = arith_out;
            3'b001:  sum = arith_out;
            3'b010:  sum = arith_out;
            3'b011:  sum = or_out;
            3'b100:  sum = and_out;
            3'b101:  sum = xor_out;
            3'b110:  sum = xnor_out;
            default: sum = 64'b0;
        endcase
    end

endmodule
