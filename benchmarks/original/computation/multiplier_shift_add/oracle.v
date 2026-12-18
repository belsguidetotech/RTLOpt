`timescale 1ns/1ps
module multiplier_shift_add_tb;
    reg [7:0] a,b;
    wire [15:0] product;
    reg [15:0] expected;
    integer i,j;

    multiplier_shift_add dut(a,b,product);

    initial begin
        for(i=0;i<256;i=i+1)
            for(j=0;j<256;j=j+1) begin
                a=i; b=j;
                expected=i*j;
                #1;
                if(product !== expected)
                    $fatal(1,"Multiplier mismatch");
            end

        $display("RTLRECIPE_MULTIPLIER_SHIFT_ADD_PASS");
        $finish;
    end
endmodule
