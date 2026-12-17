module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);

    // 64-bit adder instances for each arithmetic operation
    wire [63:0] add_a_b;
    wire [63:0] sub_a_b;
    wire [63:0] sub_b_a;

    // Carry-out signals (not exposed, but needed for correct operation)
    wire c_out_add_a_b;
    wire c_out_sub_a_b;
    wire c_out_sub_b_a;

    // Instantiate 64-bit adders for each operation
    assign {c_out_add_a_b, add_a_b} = a + b;
    assign {c_out_sub_a_b, sub_a_b} = a - b;
    assign {c_out_sub_b_a, sub_b_a} = b - a;

    // 3-to-1 64-bit multiplexer to select the correct result
    always @(*) begin
        case (Oper)
            3'b000: sum = add_a_b;
            3'b001: sum = sub_a_b;
            3'b010: sum = sub_b_a;
            3'b011: sum = a | b;
            3'b100: sum = a & b;
            3'b101: sum = a ^ b;
            3'b110: sum = ~(a ^ b);
            default: sum = 64'b0;
        endcase
    end

endmodule
