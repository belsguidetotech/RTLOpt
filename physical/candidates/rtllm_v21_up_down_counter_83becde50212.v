module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] t;
wire [15:0] next_count;

assign t[0] = 1'b1;

genvar i;
generate
    for (i = 0; i < 15; i = i + 1) begin : g_chain
        assign t[i+1] = t[i] & ~(count[i] ^ up_down);
    end
endgenerate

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
