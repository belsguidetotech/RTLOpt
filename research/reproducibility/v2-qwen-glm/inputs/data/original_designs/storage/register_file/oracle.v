`timescale 1ns/1ps
module register_file_tb;
    reg clk=0,rst=0,we=0; reg [2:0] wa=0,ra=0,rb=0; reg [15:0] wd=0;
    wire [15:0] qa,qb;
    register_file dut(clk,rst,we,wa,ra,rb,wd,qa,qb);
    always #5 clk=~clk;
    reg [15:0] model [0:7]; integer i,j;
    task step;
        input reset,write_enable; input [2:0] addr,x,y; input [15:0] data;
        begin
            @(negedge clk); rst=reset; we=write_enable; wa=addr; ra=x; rb=y; wd=data;
            #1;
            if(!reset && (qa!==model[x] || qb!==model[y])) $fatal(1,"read before edge");
            if(reset) for(j=0;j<8;j=j+1) model[j]=0;
            else if(write_enable) model[addr]=data;
            @(posedge clk); #1;
            if(qa!==model[x] || qb!==model[y]) $fatal(1,"register file mismatch");
        end
    endtask
    initial begin
        step(1,1,0,0,7,65535);
        for(i=0;i<8;i=i+1) step(0,1,i,i,7-i,16'h1000+i);
        for(i=0;i<512;i=i+1) step(i%109==0,i%3!=0,i%8,(i*3)%8,(i*5+2)%8,i*193);
        for(i=0;i<8;i=i+1) step(0,0,0,i,i,0);
        $display("RTLRECIPE_REGISTER_FILE_PASS"); $finish;
    end
endmodule
