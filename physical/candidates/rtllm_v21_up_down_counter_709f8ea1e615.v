module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] l;
wire [3:0]  g;
wire [15:0] t;
wire [15:0] next_count;

// direction-qualified literals: up_down=1 -> l=count, up_down=0 -> l=~count
assign l = ~(count ^ {16{up_down}});

// 4-bit group ANDs
assign g[0] = &l[3:0];
assign g[1] = &l[7:4];
assign g[2] = &l[11:8];
assign g[3] = &l[15:12];

// shared group prefixes
wire p1, p2, p3;
assign p1 = g[0];
assign p2 = g[0] & g[1];
assign p3 = g[0] & g[1] & g[2];

// toggle prefix per bit
assign t[0]  = 1'b1;
assign t[1]  = l[0];
assign t[2]  = l[0] & l[1];
assign t[3]  = l[0] & l[1] & l[2];

assign t[4]  = p1;
assign t[5]  = p1 & l[4];
assign t[6]  = p1 & l[4] & l[5];
assign t[7]  = p1 & l[4] & l[5] & l[6];

assign t[8]  = p2;
assign t[9]  = p2 & l[8];
assign t[10] = p2 & l[8] & l[9];
assign t[11] = p2 & l[8] & l[9] & l[10];

assign t[12] = p3;
assign t[13] = p3 & l[12];
assign t[14] = p3 & l[12] & l[13];
assign t[15] = p3 & l[12] & l[13] & l[14];

assign next_count = count ^ t;

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= next_count;
    end
end

endmodule
