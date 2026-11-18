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
    wire signed [15:0] next_acc;

    assign acc_feedback = reset ? 16'sd0 : acc;
    assign next_acc = acc_feedback + product_reg;

    always @(posedge clk) begin
        a_reg <= a;
        b_reg <= b;
        product_reg <= a_reg * b_reg;
        acc <= reset ? 16'sd0 : (acc + product_reg);
        z <= acc;
    end
endmodule
