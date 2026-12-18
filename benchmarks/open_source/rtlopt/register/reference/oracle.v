
`timescale 1ns/1ps
module register_tb;
 reg clk=0,reset=0,reg_write=0;
 reg [4:0] read_addr1=0,read_addr2=0,write_addr=0;
 reg [31:0] write_data=0; wire [31:0] read_data1,read_data2;
 reg [31:0] model[0:31]; integer i,j,k,seed;
 register_ref dut(clk,reset,read_addr1,read_addr2,write_addr,write_data,reg_write,read_data1,read_data2);
 function [31:0] expected(input [4:0] a); begin
   if(a==0) expected=0;
   else if(reg_write && write_addr==a) expected=write_data;
   else expected=model[a];
 end endfunction
 task check; begin
   #2;
   if(read_data1 !== expected(read_addr1) || read_data2 !== expected(read_addr2))
     $fatal(1,"register mismatch at %0t a1=%d a2=%d",$time,read_addr1,read_addr2);
 end endtask
 task reset_model; begin
   for(k=0;k<32;k=k+1) model[k]=0;
   model[29]=32'h7fc;
 end endtask
 task pulse; begin
   #2; clk=1;
   if(reset) reset_model;
   else if(reg_write && write_addr!=0) model[write_addr]=write_data;
   check; #2; clk=0;
 end endtask
 initial begin
   seed=4102; reset_model; check;
   reset=1; reset_model; check; pulse; reset=0;
   for(i=0;i<32;i=i+1) begin
     reg_write=1; write_addr=i; write_data=32'h12340000+i;
     read_addr1=i; read_addr2=0; check; pulse;
   end
   reg_write=0;
   for(i=0;i<32;i=i+1) for(j=0;j<32;j=j+1) begin
     read_addr1=i; read_addr2=j; check;
   end
   for(i=0;i<4096;i=i+1) begin
     read_addr1=$random(seed); read_addr2=$random(seed);
     write_addr=$random(seed); write_data=$random(seed); reg_write=$random(seed);
     if(i%127==0) begin reset=1; reset_model; end
     check; pulse; reset=0; check;
   end
   $display("RTLRECIPE_REGISTER_PASS"); $finish;
 end
endmodule
