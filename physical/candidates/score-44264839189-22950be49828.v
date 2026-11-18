module alu_64bit(
    input  [63:0] a, b,
    input  [2:0]  Oper,
    output reg [63:0] sum
);

    reg [63:0] op1, op2;
    reg        cin;
    reg        use_arith;

    always @(*) begin
        op1       = a;
        op2       = b;
        cin       = 1'b0;
        use_arith = 1'b0;
        sum       = 64'b0;

        case (Oper)
            3'b000: begin
                op1 = a; op2 = b;  cin = 1'b0; use_arith = 1'b1;
            end
            3'b001: begin
                op1 = a; op2 = ~b; cin = 1'b1; use_arith = 1'b1;
            end
            3'b010: begin
                op1 = b; op2 = ~a; cin = 1'b1; use_arith = 1'b1;
            end
            3'b011: sum = a | b;
            3'b100: sum = a & b;
            3'b101: sum = a ^ b;
            3'b110: sum = ~(a ^ b);
            default: sum = 64'b0;
        endcase

        if (use_arith)
            sum = op1 + op2 + {63'b0, cin};
    end

endmodule
