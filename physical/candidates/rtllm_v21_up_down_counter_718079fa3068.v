module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

    wire [15:0] d;
    wire [15:0] t;

    // d[j] is 1 when bit j allows a toggle of higher bits:
    // up (up_down=1): bit is 1; down (up_down=0): bit is 0
    assign d = ~(count ^ {16{up_down}});

    assign t[0] = 1'b1;

    genvar i;
    generate
        for (i = 1; i < 16; i = i + 1) begin : g_toggle
            assign t[i] = &d[i-1:0];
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
