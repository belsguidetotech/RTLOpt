
`timescale 1ns/1ps
module mux_large_tb;
 reg [7:0] words[0:9]; reg [3:0] sel; wire [7:0] block_out;
 integer i,j,k,seed;
 mux_large_ref dut(words[0],words[1],words[2],words[3],words[4],words[5],words[6],words[7],words[8],words[9],sel,block_out);
 task check; begin
   #2;
   if(block_out !== words[sel<10 ? sel : 0]) $fatal(1,"mux mismatch sel=%d",sel);
 end endtask
 initial begin
   seed=4103;
   for(k=0;k<10;k=k+1) words[k]=k;
   for(j=0;j<16;j=j+1) begin sel=j; check; end
   for(i=0;i<1024;i=i+1) begin
     for(k=0;k<10;k=k+1) words[k]=$random(seed);
     for(j=0;j<16;j=j+1) begin sel=j; check; end
   end
   $display("RTLRECIPE_MUX_LARGE_PASS"); $finish;
 end
endmodule
