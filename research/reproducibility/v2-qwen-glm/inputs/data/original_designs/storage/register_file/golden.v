`timescale 1ns/1ps
module register_file(input wire clk,rst,we,
    input wire [2:0] wa,ra,rb,
    input wire [15:0] wd,
    output reg [15:0] qa,qb);
    reg [15:0] mem [0:7]; integer i;
    always @(posedge clk) begin
        if(rst) for(i=0;i<8;i=i+1) mem[i]<=16'd0;
        else if(we) mem[wa]<=wd;
    end
    always @* begin qa=mem[ra]; qb=mem[rb]; end
endmodule
