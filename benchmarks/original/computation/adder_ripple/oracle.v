`timescale 1ns/1ps
module adder_ripple_tb;
    reg [15:0] a,b;
    reg cin;
    wire [15:0] sum;
    wire cout;
    reg [16:0] expected;
    integer i,seed;

    adder_ripple dut(a,b,cin,sum,cout);

    task check;
        begin
            #1;
            expected = {1'b0,a} + {1'b0,b} + cin;
            if ({cout,sum} !== expected)
                $fatal(1,"Adder mismatch");
        end
    endtask

    initial begin
        seed=12345;
        a=0; b=0; cin=0; check;
        a=16'hffff; b=16'hffff; cin=1; check;
        a=16'hffff; b=0; cin=1; check;

        for(i=0;i<4096;i=i+1) begin
            a=$random(seed);
            b=$random(seed);
            cin=$random(seed);
            check;
        end

        $display("RTLRECIPE_ADDER_RIPPLE_PASS");
        $finish;
    end
endmodule
