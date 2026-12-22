module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

    wire [3:0] ones;
    wire [3:0] zeros;
    wire [3:0] p;
    wire [3:0] c;
    wire [15:0] t;
    wire [3:0] lt [0:3];

    genvar g;
    generate
        for (g = 0; g < 4; g = g + 1) begin : g_nib
            assign ones[g]  = &count[4*g+3:4*g];
            assign zeros[g] = ~|count[4*g+3:4*g];
            assign p[g]     = up_down ? ones[g] : zeros[g];

            assign lt[g][0] = 1'b1;
            assign lt[g][1] = up_down ? count[4*g] : ~count[4*g];
            assign lt[g][2] = up_down ? &count[4*g+1:4*g] : ~|count[4*g+1:4*g];
            assign lt[g][3] = up_down ? &count[4*g+2:4*g] : ~|count[4*g+2:4*g];

            assign t[4*g+0] = c[g];
            assign t[4*g+1] = c[g] & lt[g][1];
            assign t[4*g+2] = c[g] & lt[g][2];
            assign t[4*g+3] = c[g] & lt[g][3];
        end
    endgenerate

    assign c[0] = 1'b1;
    assign c[1] = p[0];
    assign c[2] = p[0] & p[1];
    assign c[3] = p[0] & p[1] & p[2];

    always @(posedge clk or posedge reset) begin
        if (reset) begin
            count <= 16'b0;
        end else begin
            count <= count ^ t;
        end
    end

endmodule
