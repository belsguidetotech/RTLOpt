`timescale 1ns/1ps

module prim_flop_tb;
    reg clk = 0;
    reg rst_n = 1;
    reg d = 0;
    reg [7:0] d8 = 0;
    wire q;
    wire [7:0] q8;

    integer i;
    reg previous;
    reg [7:0] previous8;

    prim_flop dut(
        .clk_i(clk), .rst_ni(rst_n),
        .d_i(d), .q_o(q)
    );

    prim_flop #(
        .Width(8), .ResetValue(8'hA5)
    ) dut8(
        .clk_i(clk), .rst_ni(rst_n),
        .d_i(d8), .q_o(q8)
    );

    initial begin
        #1;
        rst_n = 0;
        #1;

        if(q !== 0 || q8 !== 8'hA5)
            $fatal(1,"Asynchronous reset failed");

        rst_n = 1;

        for(i=0;i<256;i=i+1) begin
            previous = q;
            previous8 = q8;

            d = i[0];
            d8 = i[7:0];
            #2;

            if(q !== previous || q8 !== previous8)
                $fatal(1,"Unexpected output change");

            clk = 1;
            #1;

            if(q !== d || q8 !== d8)
                $fatal(1,"Capture failed");

            clk = 0;
            #1;

            if(q !== d || q8 !== d8)
                $fatal(1,"Falling edge changed output");
        end

        rst_n = 0;
        #1;

        if(q !== 0 || q8 !== 8'hA5)
            $fatal(1,"Second reset failed");

        $display("RTLRECIPE_OPENTITAN_FLOP_PASS");
        $finish;
    end
endmodule
