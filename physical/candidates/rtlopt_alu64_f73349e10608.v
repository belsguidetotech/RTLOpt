module alu_64bit(
    input [63:0] a, b,
    input [2:0] Oper,
    output reg [63:0] sum
);
    reg c_out;
    wire [63:0] add_result;
    wire [63:0] sub_result;
    wire [63:0] xor_result;
    wire [63:0] and_result;
    wire [63:0] or_result;
    wire [63:0] xnor_result;
    wire [63:0] neg_a;
    wire [63:0] neg_b;
    wire [63:0] shared_adder_out;
    wire [63:0] mux_out;
    wire signed [64:0] adder_in_a;
    wire signed [64:0] adder_in_b;
    wire signed [64:0] adder_out;

    // Shared adder/subtractor
    assign adder_in_a = $signed({1'b0, a});
    assign adder_in_b = $signed({1'b0, b});
    assign adder_out = adder_in_a + adder_in_b;

    // Two's complement for subtraction
    assign neg_a = ~a + 1;
    assign neg_b = ~b + 1;

    // Shared adder for a + b and a - b
    assign shared_adder_out = adder_out[63:0];

    // MUX to select correct operation result
    assign mux_out = (Oper == 3'b000) ? shared_adder_out :
                    (Oper == 3'b001) ? (a + (~b + 1)) :
                    (Oper == 3'b010) ? (b + (~a + 1)) :
                    (Oper == 3'b011) ? (a | b) :
                    (Oper == 3'b100) ? (a & b) :
                    (Oper == 3'b101) ? (a ^ b) :
                    (Oper == 3'b110) ? (~(a ^ b)) :
                    64'b0;

    // Final assignment to output
    always @(*) begin
        sum = mux_out;
    end
endmodule
