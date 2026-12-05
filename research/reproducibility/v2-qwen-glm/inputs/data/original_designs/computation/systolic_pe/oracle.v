`timescale 1ns/1ps
module systolic_pe_tb;
    reg clk=0, rst=0, en=0;
    reg signed [7:0] a=0,b=0;
    wire signed [7:0] a_out,b_out;
    wire signed [31:0] acc;
    systolic_pe dut(clk,rst,en,a,b,a_out,b_out,acc);
    always #5 clk=~clk;
    integer i, aa, bb;
    reg signed [31:0] expected;
    reg signed [7:0] ea,eb;
    task step;
        input reset, enable;
        input signed [7:0] x,y;
        begin
            @(negedge clk); rst=reset; en=enable; a=x; b=y;
            if(reset) begin expected=0; ea=0; eb=0; end
            else if(enable) begin aa=x; bb=y; expected=expected+aa*bb; ea=x; eb=y; end
            @(posedge clk); #1;
            if(acc!==expected || a_out!==ea || b_out!==eb) $fatal(1,"PE mismatch");
        end
    endtask
    initial begin
        step(1,0,0,0); step(0,1,-128,-128); step(0,1,-128,127);
        step(0,0,127,127); step(0,1,127,127);
        for(i=0;i<1024;i=i+1) step(i%137==0,i%5!=0,(i*37+11),(i*71+9));
        $display("RTLRECIPE_SYSTOLIC_PE_PASS"); $finish;
    end
endmodule
