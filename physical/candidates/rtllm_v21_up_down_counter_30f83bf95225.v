module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

    wire signed [15:0] delta;
    assign delta = up_down ? 16'd1 : 16'd65535;

    always @(posedge clk or posedge reset)
    begin
        if (reset)
            count <= 16'b0;
        else
            count <= count + delta;
    end

endmodule
