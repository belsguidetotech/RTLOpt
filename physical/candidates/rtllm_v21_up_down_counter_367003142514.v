module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

    wire [15:0] x;
    wire [15:0] t;

    assign x = count ^ {16{~up_down}};

    assign t[0] = 1'b1;

    genvar i;
    generate
        for (i = 1; i < 16; i = i + 1) begin : g_toggle
            assign t[i] = t[i-1] & x[i-1];
        end
    endgenerate

    always @(posedge clk or posedge reset)
    begin
        if (reset) begin
            count <= 16'b0;
        end else begin
            count <= count ^ t;
        end
    end

endmodule
