`timescale 1ns/1ps
module address_generator(input wire clk,rst,start,advance,
    input wire [15:0] base,row_stride,col_stride,input wire [3:0] rows,cols,
    output reg valid,done,output reg [15:0] addr);
    reg [15:0] row_base,rs,cs; reg [3:0] r,c,nr,nc;
    always @(posedge clk) begin
        if(rst) begin valid<=0; done<=0; addr<=0; row_base<=0; rs<=0; cs<=0; r<=0; c<=0; nr<=0; nc<=0; end
        else begin
            done<=0;
            if(!valid) begin
                if(start) begin
                    addr<=base; row_base<=base; rs<=row_stride; cs<=col_stride; nr<=rows; nc<=cols; r<=0; c<=0;
                    if(rows==0 || cols==0) begin valid<=0; done<=1; end else valid<=1;
                end
            end else if(advance) begin
                if(c==nc-1) begin
                    if(r==nr-1) begin valid<=0; done<=1; end
                    else begin r<=r+1; c<=0; row_base<=row_base+rs; addr<=row_base+rs; end
                end else begin c<=c+1; addr<=addr+cs; end
            end
        end
    end
endmodule
