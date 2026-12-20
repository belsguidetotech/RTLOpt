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
        // Compute next count using signed arithmetic
        // up_down ? 1 : -1 gives +1 or -1 respectively
        // The conditional assignment handles wrap-around explicitly
        if (up_down && count == 16'hFFFF) begin
            count <= 16'b0; 
        end else if (!up_down && count == 16'b0) begin
            count <= 16'hFFFF; 
        end else begin
            count <= count + (up_down ? 16'd1 : -16'd1);
        end
    end
end

endmodule
