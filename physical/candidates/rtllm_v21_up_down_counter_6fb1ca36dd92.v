module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] x;
wire [15:0] t;
wire [3:0]  lp0;
wire [3:0]  lp1;
wire [3:0]  lp2;
wire [3:0]  lp3;
wire [2:0]  g;
wire [3:0]  cp;

assign x = count ^ {16{~up_down}};

// Local prefixes within each nibble
assign lp0[0] = 1'b1;
assign lp0[1] = x[0];
assign lp0[2] = x[0] & x[1];
assign lp0[3] = x[0] & x[1] & x[2];

assign lp1[0] = 1'b1;
assign lp1[1] = x[4];
assign lp1[2] = x[4] & x[5];
assign lp1[3] = x[4] & x[5] & x[6];

assign lp2[0] = 1'b1;
assign lp2[1] = x[8];
assign lp2[2] = x[8] & x[9];
assign lp2[3] = x[8] & x[9] & x[10];

assign lp3[0] = 1'b1;
assign lp3[1] = x[12];
assign lp3[2] = x[12] & x[13];
assign lp3[3] = x[12] & x[13] & x[14];

// Nibble all-match signals
assign g[0] = &x[3:0];
assign g[1] = &x[7:4];
assign g[2] = &x[11:8];

// Group carry prefixes
assign cp[0] = 1'b1;
assign cp[1] = g[0];
assign cp[2] = g[0] & g[1];
assign cp[3] = g[0] & g[1] & g[2];

// Toggle mask
assign t[3:0]   = {4{cp[0]}} & lp0;
assign t[7:4]   = {4{cp[1]}} & lp1;
assign t[11:8]  = {4{cp[2]}} & lp2;
assign t[15:12] = {4{cp[3]}} & lp3;

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= count ^ t;
    end
end

endmodule
