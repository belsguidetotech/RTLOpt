module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

    wire [15:0] tu;
    wire [15:0] td;
    wire [15:0] t;

    assign tu[0] = 1'b1;
    assign td[0] = 1'b1;

    genvar i;
    generate
        for (i = 1; i < 16; i = i + 1) begin : g_chain
            assign tu[i] = tu[i-1] & count[i-1];
            assign td[i] = td[i-1] & ~count[i-1];
        end
    endgenerate

    assign t = up_down ? tu : td;

    always @(posedge clk or posedge reset) begin
        if (reset) begin
            count <= 16'b0;
        end else begin
            count <= count ^ t;
        end
    end

endmodule
