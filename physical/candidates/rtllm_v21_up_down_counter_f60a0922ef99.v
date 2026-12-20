module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0; 
    end else begin
        count <= up_down ? (count == 16'hFFFF ? 16'b0 : count + 1) : (count == 16'b0 ? 16'hFFFF : count - 1);
    end
end

endmodule
