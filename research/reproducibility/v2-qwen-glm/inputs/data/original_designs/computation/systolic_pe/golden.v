`timescale 1ns/1ps
module systolic_pe(input wire clk, rst, en,
    input wire signed [7:0] a, b,
    output reg signed [7:0] a_out, b_out,
    output reg signed [31:0] acc);
    wire signed [15:0] product = a * b;
    always @(posedge clk) begin
        if (rst) begin a_out <= 0; b_out <= 0; acc <= 0; end
        else if (en) begin
            a_out <= a; b_out <= b;
            acc <= acc + {{16{product[15]}},product};
        end
    end
endmodule
