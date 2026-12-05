`timescale 1ns/1ps
module synchronous_fifo_tb;
    reg clk = 0;
    always #5 clk = ~clk;
    reg rst = 1, wr_en = 0, rd_en = 0;
    reg [15:0] data_in = 0;
    wire [15:0] data_out;
    wire full, empty;
    synchronous_fifo dut (clk, rst, wr_en, rd_en, data_in, data_out, full, empty);
    reg [15:0] queue [0:7];
    reg [15:0] expected_out = 0;
    integer used = 0;
    integer cycles = 0;
    integer j, k;
    reg [31:0] prng = 32'hc0ffee11;
    task step;
        input reset, w, r;
        input [15:0] value;
        reg push, pop;
        integer i;
        begin
            @(negedge clk);
            rst = reset; wr_en = w; rd_en = r; data_in = value;
            // Queue scoreboard does not use DUT pointers or status to decide acceptance.
            push = w && (used < 8);
            pop = r && (used > 0);
            @(posedge clk);
            if (reset) begin
                used = 0;
                expected_out = 0;
            end else begin
                if (pop) begin
                    expected_out = queue[0];
                    for (i = 0; i < 7; i = i + 1) queue[i] = queue[i+1];
                    used = used - 1;
                end
                if (push) begin
                    queue[used] = value;
                    used = used + 1;
                end
            end
            #1;
            cycles = cycles + 1;
            if (full !== (used == 8) || empty !== (used == 0) || data_out !== expected_out)
                $fatal(1, "FIFO mismatch cycle %0d occupancy %0d expected %h actual %h full %b empty %b", cycles, used, expected_out, data_out, full, empty);
        end
    endtask
    initial begin
        step(1, 1, 1, 16'hffff);
        step(0, 0, 1, 0); // underflow
        step(0, 1, 1, 16'h1234); // empty: write only, no bypass
        step(0, 0, 1, 0);
        for (j = 0; j < 8; j = j + 1) step(0, 1, 0, 16'h1000 + j);
        step(0, 1, 0, 16'hdead); // overflow ignored
        step(0, 1, 1, 16'hbeef); // full: read only
        for (j = 0; j < 32; j = j + 1) step(0, 1, 1, 16'h2000 + j);
        for (j = 0; j < 9; j = j + 1) step(0, 0, 1, 0);
        for (j = 0; j < 4; j = j + 1) step(0, 1, 0, j);
        step(1, 1, 1, 16'hffff); // reset with queued data
        for (k = 0; k < 512; k = k + 1) begin
            prng = prng ^ (prng << 13);
            prng = prng ^ (prng >> 17);
            prng = prng ^ (prng << 5);
            step((k % 101) == 0, prng[0], prng[1], prng[31:16]);
        end
        for (j = 0; j < 9; j = j + 1) step(0, 0, 1, 0);
        $display("RTLRECIPE_FIFO_PASS");
        $finish;
    end
    initial begin
        #20000;
        $fatal(1, "FIFO oracle timeout");
    end
endmodule
