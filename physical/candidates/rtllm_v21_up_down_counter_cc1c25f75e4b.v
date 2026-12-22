module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] d;
wire [15:0] p;
wire [15:0] t;
wire [3:0]  G;
wire [3:0]  C;

assign d = ~(count ^ {16{up_down}});

genvar k;
generate
    for (k = 0; k < 4; k = k + 1) begin : gen_nibble
        assign p[4*k]   = 1'b1;
        assign p[4*k+1] = d[4*k];
        assign p[4*k+2] = d[4*k] & d[4*k+1];
        assign p[4*k+3] = d[4*k] & d[4*k+1] & d[4*k+2];
        assign G[k]     = d[4*k] & d[4*k+1] & d[4*k+2] & d[4*k+3];
        assign t[4*k]   = C[k] & p[4*k];
        assign t[4*k+1] = C[k] & p[4*k+1];
        assign t[4*k+2] = C[k] & p[4*k+2];
        assign t[4*k+3] = C[k] & p[4*k+3];
    end
endgenerate

assign C[0] = 1'b1;
assign C[1] = G[0];
assign C[2] = G[0] & G[1];
assign C[3] = G[0] & G[1] & G[2];

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= count ^ t;
    end
end

endmodule
