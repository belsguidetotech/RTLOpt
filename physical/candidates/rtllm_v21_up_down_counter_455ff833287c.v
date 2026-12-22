module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] t;
wire [16:0] c;
wire [15:0] next_count;

assign t = count ^ {16{~up_down}};
assign c[0] = 1'b1;

genvar i;
generate
    for (i = 0; i < 16; i = i + 1) begin : carry_chain
        assign c[i+1] = c[i] & t[i];
    end
endgenerate

assign next_count = count ^ c[15:0];

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= next_count;
    end
end

endmodule
