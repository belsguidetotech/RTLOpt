module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] t;
wire [15:0] toggle;

wire [2:0] g;
wire [3:0] cin;
wire [3:0] p1;
wire [3:0] p2;
wire [3:0] p3;

assign t = count ^ {16{~up_down}};

genvar k;
generate
    for (k = 0; k < 4; k = k + 1) begin : gen_grp
        assign p1[k] = t[4*k];
        assign p2[k] = t[4*k] & t[4*k+1];
        assign p3[k] = p2[k] & t[4*k+2];
        assign toggle[4*k]   = cin[k];
        assign toggle[4*k+1] = cin[k] & p1[k];
        assign toggle[4*k+2] = cin[k] & p2[k];
        assign toggle[4*k+3] = cin[k] & p3[k];
    end
endgenerate

assign g[0] = p3[0] & t[3];
assign g[1] = p3[1] & t[7];
assign g[2] = p3[2] & t[11];

assign cin[0] = 1'b1;
assign cin[1] = g[0];
assign cin[2] = g[0] & g[1];
assign cin[3] = cin[2] & g[2];

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= count ^ toggle;
    end
end

endmodule
