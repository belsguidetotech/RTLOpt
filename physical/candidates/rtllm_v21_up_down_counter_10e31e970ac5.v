module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] d;
wire [15:0] t;
wire [15:0] next_count;

assign d = count ^ {16{~up_down}};

assign t[0] = 1'b1;

genvar i;
generate
    for (i = 1; i < 16; i = i + 1) begin : toggle_chain
        assign t[i] = t[i-1] & d[i-1];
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
