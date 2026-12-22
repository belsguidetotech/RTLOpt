`timescale 1ns/1ns

module verified_JC_counter(
   input                clk ,
   input                rst_n,

   output reg [63:0]     Q
);
    reg [63:1] s;
    reg        lsb_n;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            s     <= 63'd0;
            lsb_n <= 1'b1;
        end
        else begin
            s     <= {lsb_n, s[63:2]};
            lsb_n <= ~s[1];
        end
    end

    always @* begin
        Q = {s, ~lsb_n};
    end
endmodule
