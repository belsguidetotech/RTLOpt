module mac (
    input clk,
    input signed [7:0] a, b,
    input reset,
    output reg signed [15:0] z
);

    reg signed [7:0] a_reg, b_reg;
    reg signed [15:0] product_reg;
    reg signed [15:0] acc;

    wire signed [15:0] acc_feedback;
    wire signed [15:0] acc_next;

    assign acc_feedback = reset ? 16'sd0 : acc;
    assign acc_next = acc_feedback + (reset ? 16'sd0 : product_reg);

    always @(posedge clk) begin
        a_reg <= a;
        b_reg <= b;

        product_reg <= a_reg * b_reg;

        acc <= acc_next;

        z <= acc;
    end
endmodule
