module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] dir_match;
wire [15:0] carry;

assign dir_match = ~(count ^ {16{up_down}});

assign carry[0] = 1'b1;

genvar i;
generate
    for (i = 1; i < 16; i = i + 1) begin : gen_carry
        assign carry[i] = &dir_match[i-1:0];
    end
endgenerate

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= count ^ carry;
    end
end

endmodule
