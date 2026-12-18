
`timescale 1ns/1ps
module adder_select_tb;
 reg s; reg [31:0] A,B,C,D; wire [32:0] Z;
 reg [32:0] expected; integer i,j,seed;
 adder_select_ref dut(s,A,B,C,D,Z);
 task check; begin
   #2; expected=s ? ({1'b0,A}+{1'b0,B}) : ({1'b0,C}+{1'b0,D});
   if(Z !== expected) $fatal(1,"adder select mismatch s=%b expected=%h got=%h",s,expected,Z);
 end endtask
 initial begin
   seed=4101; A=0; B=0; C=0; D=0; s=0; check; s=1; check;
   A=32'hffffffff; B=1; C=32'hffffffff; D=32'hffffffff;
   s=0; check; s=1; check;
   for(i=0;i<4096;i=i+1) begin
     A=$random(seed); B=$random(seed); C=$random(seed); D=$random(seed);
     for(j=0;j<2;j=j+1) begin s=j; check; end
   end
   $display("RTLRECIPE_ADDER_SELECT_PASS"); $finish;
 end
endmodule
