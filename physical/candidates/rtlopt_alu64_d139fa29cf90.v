module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
    reg [63:0] op_a, op_b;
    reg c_in;
    reg [63:0] adder_result;
    reg c_out;

    always @(*) begin
        // Operand selection and inversion logic for arithmetic operations
        case(Oper)
            3'b000: begin // a + b
                op_a = a;
                op_b = b;
                c_in = 1'b0;
            end
            3'b001: begin // a - b
                op_a = a;
                op_b = ~b;
                c_in = 1'b1;
            end
            3'b010: begin // b - a
                op_a = b;
                op_b = ~a;
                c_in = 1'b1;
            end
            default: begin // Bitwise ops and default
                op_a = a;
                op_b = b;
                c_in = 1'b0;
            end
        endcase

        // Perform addition
        {c_out, adder_result} = op_a + op_b + c_in;

        // Select output based on operation
        case(Oper)
            3'b000, 3'b001, 3'b010: begin
                sum = adder_result;
            end
            3'b011: begin
                sum = a | b;
            end
            3'b100: begin
                sum = a & b;
            end
            3'b101: begin
                sum = a ^ b;
            end
            3'b110: begin
                sum = ~(a ^ b);
            end
            3'b111: begin
                sum = 64'b0;
            end
            default: begin
                sum = 64'b0;
            end
        endcase
    end
endmodule
