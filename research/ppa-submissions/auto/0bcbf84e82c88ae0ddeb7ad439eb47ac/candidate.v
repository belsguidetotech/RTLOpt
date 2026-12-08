module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
    // Internal signals for arithmetic units
    wire [63:0] add_out;
    wire [63:0] sub_ab_out;
    wire [63:0] sub_ba_out;
    wire [63:0] logic_out;
    wire [63:0] bitwise_out;
    wire [63:0] xor_out;
    wire [63:0] xnor_out;
    wire [63:0] zero_out;

    // Dedicated 64-bit adder
    assign add_out = a + b;

    // Dedicated 64-bit subtractor: a - b
    assign sub_ab_out = a - b;

    // Dedicated 64-bit subtractor: b - a
    assign sub_ba_out = b - a;

    // Logic operations (OR, AND, XOR, XNOR)
    assign logic_out   = a | b;
    assign bitwise_out = a & b;
    assign xor_out     = a ^ b;
    assign xnor_out    = ~(a ^ b);

    // Zero constant
    assign zero_out = 64'b0;

    // 8:1 word-wide multiplexer selection
    always @(*) begin
        case(Oper)
            3'b000: sum = add_out;
            3'b001: sum = sub_ab_out;
            3'b010: sum = sub_ba_out;
            3'b011: sum = logic_out;
            3'b100: sum = bitwise_out;
            3'b101: sum = xor_out;
            3'b110: sum = xnor_out;
            default: sum = zero_out;
        endcase
    end
endmodule
