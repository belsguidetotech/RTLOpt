module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
    reg c_out;
    reg [63:0] b_inv;
    reg [63:0] a_inv;
    reg [63:0] adder_a;
    reg [63:0] adder_b;
    reg [63:0] adder_result;
    reg adder_cin;

    // Bitwise inverter for operands
    assign b_inv = ~b;
    assign a_inv = ~a;

    // Operand selection for adder inputs and carry-in
    always @(*) begin
        case(Oper)
            3'b000: begin // a + b
                adder_a = a;
                adder_b = b;
                adder_cin = 1'b0;
            end
            3'b001: begin // a - b = a + (~b) + 1
                adder_a = a;
                adder_b = b_inv;
                adder_cin = 1'b1;
            end
            3'b010: begin // b - a = b + (~a) + 1
                adder_a = b;
                adder_b = a_inv;
                adder_cin = 1'b1;
            end
            3'b011: begin // a | b
                adder_a = 64'd0;
                adder_b = 64'd0;
                adder_cin = 1'b0;
            end
            3'b100: begin // a & b
                adder_a = 64'd0;
                adder_b = 64'd0;
                adder_cin = 1'b0;
            end
            3'b101: begin // a ^ b
                adder_a = 64'd0;
                adder_b = 64'd0;
                adder_cin = 1'b0;
            end
            3'b110: begin // a ~^ b (XNOR)
                adder_a = 64'd0;
                adder_b = 64'd0;
                adder_cin = 1'b0;
            end
            default: begin // 3'b111: zero
                adder_a = 64'd0;
                adder_b = 64'd0;
                adder_cin = 1'b0;
            end
        endcase
    end

    // 64-bit adder
    assign adder_result = adder_a + adder_b + adder_cin;

    // Result selection logic
    always @(*) begin
        case(Oper)
            3'b000: sum = adder_result;
            3'b001: sum = adder_result;
            3'b010: sum = adder_result;
            3'b011: sum = a | b;
            3'b100: sum = a & b;
            3'b101: sum = a ^ b;
            3'b110: sum = ~(a ^ b);
            default: sum = 64'd0;
        endcase
    end

    // Internal carry-out (not exposed)
    always @(*) begin
        case(Oper)
            3'b000: c_out = (adder_a + adder_b + adder_cin) >> 64;
            3'b001: c_out = (adder_a + adder_b + adder_cin) >> 64;
            3'b010: c_out = (adder_a + adder_b + adder_cin) >> 64;
            default: c_out = 1'b0;
        endcase
    end
endmodule
