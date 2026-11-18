module mac (
    input clk,
    input signed [7:0] a, b,
    input reset,
    output reg signed [15:0] z
);

    reg signed [7:0] a_reg, b_reg;
    reg signed [15:0] product_reg;
    reg signed [15:0] acc;

    wire signed [15:0] product_next;
    wire signed [15:0] acc_next;

    assign product_next = a_reg * b_reg;
    assign acc_next = acc + product_reg;

    always @(posedge clk) begin
        a_reg <= a;
        b_reg <= b;

        product_reg <= product_next;

        if (reset)
            acc <= 16'sd0;
        else
            acc <= acc_next;

        z <= acc;
    end

endmodule
