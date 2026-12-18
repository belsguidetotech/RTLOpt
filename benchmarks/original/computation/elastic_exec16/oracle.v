`timescale 1ns/1ps
module elastic_exec16_tb;
    reg clk=0, rst=1, in_valid=0, out_ready=0;
    reg [1:0] op=0;
    reg [15:0] a=0,b=0;
    wire in_ready,out_valid;
    wire [31:0] result;
    elastic_exec16 dut(clk,rst,in_valid,op,a,b,in_ready,out_valid,result,out_ready);
    always #5 clk=~clk;
    // Reference stores expected transactions, not DUT operand registers.
    reg m1=0,m2=0,advance2,accept1,held=0;
    reg [31:0] e1=0,e2=0;
    integer accepted=0, retired=0, discarded=0, stalled=0;
    integer seed=23015, i;
    reg [3:0] op_seen=0;
    function [31:0] reference_result;
        input [1:0] f;
        input [15:0] x,y;
        begin
            case(f)
                0: reference_result={16'd0,x}+{16'd0,y};
                1: reference_result=x*y;
                2: reference_result={16'd0,x^y};
                3: reference_result=(x<=y)?x:y;
            endcase
        end
    endfunction
    task tick;
        input reset_value, valid_value, ready_value;
        input [1:0] op_value;
        input [15:0] av,bv;
        begin
            @(negedge clk);
            rst=reset_value; out_ready=ready_value;
            if (!held || rst) begin
                in_valid=valid_value; op=op_value; a=av; b=bv;
            end
            #1;
            advance2=!m2 || out_ready;
            accept1=!m1 || advance2;
            if (in_ready !== accept1 || out_valid !== m2)
                $fatal(1,"Pipeline handshake mismatch");
            if (result !== (m2 ? e2 : 32'd0))
                $fatal(1,"Pipeline data mismatch");
            @(posedge clk);
            if (rst) begin
                discarded=discarded+m1+m2;
                m1=0; m2=0; held=0;
            end else begin
                if (m2 && out_ready) retired=retired+1;
                if (m2 && !out_ready) stalled=stalled+1;
                if (in_valid && accept1) begin
                    accepted=accepted+1; op_seen[op]=1;
                end
                if (advance2) begin m2=m1; e2=e1; end
                if (accept1) begin
                    m1=in_valid; e1=reference_result(op,a,b);
                end
                held=in_valid && !accept1;
            end
            #1;
        end
    endtask
    initial begin
        // Initialize synchronously before checking the handshake.
        @(posedge clk); #1;
        tick(0,1,1,0,16'hffff,16'hffff);
        tick(0,1,1,1,16'hffff,16'hffff);
        tick(0,1,0,2,16'h5555,16'haaaa);
        tick(0,1,0,3,7,9);
        tick(0,1,1,3,7,9);
        tick(0,1,1,3,9,7);
        // Force a reset while transactions are pending, then run random traffic.
        tick(0,1,0,0,16'h1234,16'h5678);
        tick(0,1,0,1,16'h0002,16'h0003);
        tick(1,0,0,0,0,0);
        for(i=0;i<2000;i=i+1)
            tick((i%257)==256, ($random(seed)&3)!=0,
                 ($random(seed)&3)!=0, $random(seed),
                 $random(seed), $random(seed));
        repeat(5) tick(0,0,1,0,0,0);
        if (m1 || m2 || accepted != retired+discarded ||
            op_seen !== 4'b1111 || stalled==0 || discarded==0)
            $fatal(1,"Pipeline coverage/accounting failure");
        $display("accepted=%0d retired=%0d reset_discarded=%0d stalls=%0d",
                 accepted,retired,discarded,stalled);
        $display("RTLRECIPE_ELASTIC_EXEC16_PASS");
        $finish;
    end
    initial begin #1000000; $fatal(1,"Timeout"); end
endmodule
