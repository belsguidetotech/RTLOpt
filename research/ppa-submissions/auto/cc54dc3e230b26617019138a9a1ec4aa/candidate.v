module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
    reg [63:0] add_ab, sub_ab, sub_ba;
    reg [63:0] temp_result;
    reg c_out;

    // Two parallel 64-bit adders: one for a + b, one for a - b
    assign add_ab = a + b;
    assign sub_ab = a - b;

    // Compute b - a as ~(a - b) + 1 using the same subtractor path with carry-in=1
    assign sub_ba = ~sub_ab + 1;

    // Select result based on operation
    always @(*) begin
        case(Oper)
            3'b000: temp_result = add_ab;          // a + b
            3'b001: temp_result = sub_ab;          // a - b
            3'b010: temp_result = sub_ba;          // b - a
            3'b011: temp_result = a | b;           // bitwise OR
            3'b100: temp_result = a & b;           // bitwise AND
            3'b101: temp_result = a ^ b;           // bitwise XOR
            3'b110: temp_result = ~(a ^ b);        // bitwise XNOR
            default: temp_result = 64'b0;          // undefined
        endcase
    end

    assign sum = temp_result;
endmodule
