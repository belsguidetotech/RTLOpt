module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

    wire [15:0] d;
    wire [15:0] t;
    wire [3:0]  g;
    wire [3:0]  G;

    // d[j] = 1 when bit j permits a toggle of higher bits
    // up (up_down=1): bit is 1; down (up_down=0): bit is 0
    assign d = ~(count ^ {16{up_down}});

    // group ANDs (group 3 is not needed for prefix enables)
    assign g[0] = &d[3:0];
    assign g[1] = &d[7:4];
    assign g[2] = &d[11:8];
    assign g[3] = &d[15:12];

    // group prefix enables
    assign G[0] = 1'b1;
    assign G[1] = g[0];
    assign G[2] = g[0] & g[1];
    assign G[3] = G[2] & g[2];

    genvar k;
    generate
        for (k = 0; k < 4; k = k + 1) begin : g_grp
            wire p1;
            wire p2;
            wire p3;
            assign p1 = d[4*k];
            assign p2 = d[4*k+1] & d[4*k];
            assign p3 = d[4*k+2] & p2;

            assign t[4*k]   = G[k];
            assign t[4*k+1] = G[k] & p1;
            assign t[4*k+2] = G[k] & p2;
            assign t[4*k+3] = G[k] & p3;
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
