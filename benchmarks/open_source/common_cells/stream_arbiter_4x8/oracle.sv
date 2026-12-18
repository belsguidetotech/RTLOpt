`timescale 1ns/1ps
module arbiter_tb;
 logic clk_i=0, rst_ni=0, clr_i=0;
 logic [3:0][7:0] inp_data_i;
 logic [3:0] inp_valid_i=0, inp_ready_o;
 logic [7:0] oup_data_o;
 logic oup_valid_o, oup_ready_i=0;
 int counts[4];
 int i,j,k;
 logic [7:0] held;
 logic [3:0] accepted;
 stream_arbiter_4x8 dut (.*);
 always #5 clk_i=~clk_i;
 task automatic check_transfer;
   accepted=inp_valid_i & inp_ready_o;
   if (!oup_valid_o || !$onehot(accepted)) $fatal(1,"Invalid handshake");
   for (int n=0;n<4;n++) if (accepted[n]) begin
     if (oup_data_o !== inp_data_i[n]) $fatal(1,"Wrong payload");
     counts[n]++;
   end
 endtask
 initial begin
   for(i=0;i<4;i++) begin counts[i]=0; inp_data_i[i]=8'(i+16); end
   repeat(3) @(negedge clk_i);
   rst_ni=1;
   // Continuously asserted streams, all ready, balanced service.
   inp_valid_i=4'hf; oup_ready_i=1;
   for(j=0;j<40;j++) begin
     #1; check_transfer();
     @(negedge clk_i);
   end
   for(i=0;i<4;i++) if(counts[i]!=10) $fatal(1,"Fairness failure");
   // Backpressure while all sources hold their payloads and valid.
   oup_ready_i=0; #1; held=oup_data_o;
   for(j=0;j<5;j++) begin
     if (!oup_valid_o || inp_ready_o!='0 || oup_data_o!==held)
       $fatal(1,"Stall/lock failure");
     @(negedge clk_i); #1;
   end
   @(negedge clk_i); oup_ready_i=1; #1;
   if (oup_data_o!==held) $fatal(1,"Locked payload changed");
   check_transfer();
   // Reset before independent single-request tests, avoiding withdrawal of
   // unserved valid requests in the lock-in protocol.
   @(negedge clk_i); rst_ni=0; inp_valid_i=0; oup_ready_i=0;
   repeat(3) @(negedge clk_i); rst_ni=1; oup_ready_i=1;
   for(k=0;k<4;k++) begin
     inp_valid_i=4'b1 << k; #1; check_transfer();
     if (accepted!==inp_valid_i) $fatal(1,"Wrong source selected");
     @(negedge clk_i);
   end
   inp_valid_i=0; #1;
   if(oup_valid_o) $fatal(1,"Spurious valid");
   $display("RTLRECIPE_PULP_ARBITER_PASS"); $finish;
 end
 initial begin #10000; $fatal(1,"Timeout"); end
endmodule
