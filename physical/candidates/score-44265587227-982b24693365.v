module alu_64bit(
    input  [63:0] a, b,
    input  [2:0]  Oper,
    output reg [63:0] sum
);

    wire [63:0] add_a;
    wire [63:0] raw_b;
    wire [63:0] add_b;
    wire        invert;
    wire        cin;
    wire [63:0] arith_out;

    assign add_a    = Oper[1] ? b : a;
    assign raw_b    = Oper[1] ? a : b;
    assign invert   = Oper[0] | Oper[1];
    assign cin      = invert;
    assign add_b    = invert ? ~raw_b : raw_b;
    assign arith_out = add_a + add_b + {63'b0, cin};

    always @(*) begin
        case (Oper)
            3'b000: sum = arith_out;
            3'b001: sum = arith_out;
            3'b010: sum = arith_out;
            3'b011: sum = a | b;
            3'b100: sum = a & b;
            3'b101: sum = a ^ b;
            3'b110: sum = ~(a ^ b);
            default: sum = 64'b0;
        endcase
    end

endmodule
