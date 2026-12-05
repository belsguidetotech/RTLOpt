`timescale 1ns/1ps
module round_robin_arbiter_tb;
    reg clk = 0;
    always #5 clk = ~clk;
    reg rst = 1;
    reg [3:0] req = 0;
    wire [3:0] grant;
    round_robin_arbiter dut (clk, rst, req, grant);
    integer priority_index = 0;
    integer cycles = 0;
    integer p, mask, k;
    reg [31:0] prng = 32'habcde123;
    task step;
        input reset;
        input [3:0] requests;
        reg [3:0] expected;
        integer offset, idx;
        begin
            @(negedge clk);
            rst = reset; req = requests;
            expected = 4'b0000;
            if (reset) priority_index = 0;
            else begin
                for (offset = 0; offset < 4; offset = offset + 1) begin
                    idx = (priority_index + offset) % 4;
                    if (expected == 0 && requests[idx]) begin
                        expected[idx] = 1'b1;
                    end
                end
                for (idx = 0; idx < 4; idx = idx + 1)
                    if (expected[idx]) priority_index = (idx + 1) % 4;
            end
            @(posedge clk); #1;
            cycles = cycles + 1;
            if (grant !== expected)
                $fatal(1, "Arbiter mismatch cycle %0d req %b expected %b actual %b", cycles, requests, expected, grant);
            if (!reset && ((grant & ~requests) != 0 || ((grant & (grant - 4'b0001)) != 0)))
                $fatal(1, "Invalid grant cycle %0d", cycles);
        end
    endtask
    initial begin
        step(1, 4'b1111);
        // Exercise every request mask from each of the four priority states.
        for (p = 0; p < 4; p = p + 1) begin
            for (mask = 0; mask < 16; mask = mask + 1) begin
                step(1, 0);
                if (p != 0) step(0, 4'b0001 << (p-1));
                step(0, mask[3:0]);
                step(0, 4'b0000); // idle preserves rotation
                step(0, 4'b1111);
            end
        end
        step(1, 0);
        for (k = 0; k < 24; k = k + 1) step(0, 4'b1111);
        for (k = 0; k < 512; k = k + 1) begin
            prng = prng ^ (prng << 13);
            prng = prng ^ (prng >> 17);
            prng = prng ^ (prng << 5);
            step((k % 127) == 0, prng[3:0]);
        end
        $display("RTLRECIPE_ARBITER_PASS");
        $finish;
    end
    initial begin
        #20000;
        $fatal(1, "Arbiter oracle timeout");
    end
endmodule
