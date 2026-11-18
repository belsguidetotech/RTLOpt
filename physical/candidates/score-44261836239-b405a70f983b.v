module mac (
    input clk,
    input signed [7:0] a, b,
    input reset,
    output reg signed [15:0] z
);

    reg signed [7:0] a_reg, b_reg;
    reg signed [7:0] a_reg2, b_reg2;
    reg signed [15:0] acc;

    always @(posedge clk) begin
        a_reg  <= a;
        b_reg  <= b;
        a_reg2 <= a_reg;
        b_reg2 <= b_reg;

        if (reset)
            acc <= 0;
        else
            acc <= acc + (a_reg2 * b_reg2);

        z <= acc;
    end

endmodule
