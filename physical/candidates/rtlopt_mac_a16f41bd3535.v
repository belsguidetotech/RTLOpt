module mac (
    input clk,
    input signed [7:0] a, b,
    input reset,
    output reg signed [15:0] z
);

    reg signed [7:0] a_reg, b_reg;
    reg signed [15:0] acc;
    reg signed [15:0] product_reg;

    wire signed [15:0] product_w = a_reg * b_reg;

    always @(posedge clk) begin
        // Stage 1: input registers
        a_reg <= a;
        b_reg <= b;

        // Stage 2: product register (explicit, preserving pipeline depth)
        product_reg <= product_w;

        // Stage 3: accumulate
        if (reset)
            acc <= 16'sd0;
        else
            acc <= acc + product_reg;

        // Stage 4: output register
        z <= acc;
    end
endmodule
