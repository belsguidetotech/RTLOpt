module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] t;
wire [15:0] c;
wire [15:0] next_count;
wire p0;
wire p1;
wire p2;
wire g1;
wire g2;
wire g3;

assign t = count ^ {16{~up_down}};

// Group propagates (top group not needed)
assign p0 = t[0] & t[1] & t[2] & t[3];
assign p1 = t[4] & t[5] & t[6] & t[7];
assign p2 = t[8] & t[9] & t[10] & t[11];

// Group carry-ins
assign g1 = p0;
assign g2 = p0 & p1;
assign g3 = p0 & p1 & p2;

// Shared in-group prefix terms
wire t01;
wire t012;
wire t45;
wire t456;
wire t89;
wire t89a;
wire tcd;
wire tcde;

assign t01   = t[0] & t[1];
assign t012  = t01 & t[2];
assign t45   = t[4] & t[5];
assign t456  = t45 & t[6];
assign t89   = t[8] & t[9];
assign t89a  = t89 & t[10];
assign tcd   = t[12] & t[13];
assign tcde  = tcd & t[14];

// Group 0 (carry-in = 1)
assign c[0] = 1'b1;
assign c[1] = t[0];
assign c[2] = t01;
assign c[3] = t012;

// Group 1
assign c[4] = g1;
assign c[5] = g1 & t[4];
assign c[6] = g1 & t45;
assign c[7] = g1 & t456;

// Group 2
assign c[8]  = g2;
assign c[9]  = g2 & t[8];
assign c[10] = g2 & t89;
assign c[11] = g2 & t89a;

// Group 3
assign c[12] = g3;
assign c[13] = g3 & t[12];
assign c[14] = g3 & tcd;
assign c[15] = g3 & tcde;

assign next_count = count ^ c;

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= next_count;
    end
end

endmodule
