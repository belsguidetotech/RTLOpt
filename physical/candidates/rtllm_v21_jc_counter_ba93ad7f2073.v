`timescale 1ns/1ns

module verified_JC_counter(
   input                clk ,
   input                rst_n,

   output reg [63:0]     Q
);
    reg msb_n;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            msb_n  <= 1'b1;
            Q[62:0] <= 63'd0;
        end
        else begin
            msb_n  <= Q[0];
            Q[62:0] <= {~msb_n, Q[62:1]};
        end
    end

    always @* begin
        Q[63] = ~msb_n;
    end
endmodule
