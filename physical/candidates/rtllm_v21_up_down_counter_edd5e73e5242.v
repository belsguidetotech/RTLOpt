module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] d;
wire [15:0] toggle;
wire [15:0] next_count;

assign d = count ^ {16{~up_down}};

assign toggle[0] = 1'b1;

genvar i;
generate
    for (i = 1; i < 16; i = i + 1) begin : gen_toggle
        assign toggle[i] = &d[i-1:0];
    end
endgenerate

assign next_count = count ^ toggle;

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= next_count;
    end
end

endmodule
