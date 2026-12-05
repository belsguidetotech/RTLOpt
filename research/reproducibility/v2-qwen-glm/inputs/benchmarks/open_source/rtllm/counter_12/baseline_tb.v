
`timescale 1ns/1ps

module counter_12_tb;

    reg clk;
    reg rst_n;
    reg valid_count;

    wire [3:0] out;
    reg [3:0] expected;

    integer checks;
    integer i;

    verified_counter_12 dut (
        .clk(clk),
        .rst_n(rst_n),
        .valid_count(valid_count),
        .out(out)
    );

    always #5 clk = ~clk;

    task automatic check_output;
        input [3:0] want;
        begin
            if (out !== want) begin
                $fatal(1,
                    "FAIL time=%0t expected=%0d actual=%0d reset_n=%b valid=%b",
                    $time, want, out, rst_n, valid_count
                );
            end
            checks = checks + 1;
        end
    endtask

    initial begin
        clk = 0;
        rst_n = 1;
        valid_count = 0;
        expected = 0;
        checks = 0;

        // 1. Test asynchronous active-low reset.
        #2 rst_n = 0;
        #1 check_output(4'd0);

        repeat (3) begin
            @(posedge clk);
            #1 check_output(4'd0);
        end

        // 2. Counting disabled after reset release.
        @(negedge clk);
        rst_n = 1;

        repeat (3) begin
            @(posedge clk);
            #1 check_output(4'd0);
        end

        // 3. Count and verify wraparound twice.
        @(negedge clk);
        valid_count = 1;

        for (i = 0; i < 26; i = i + 1) begin
            @(posedge clk);
            #1;
            expected = (expected == 4'd11)
                       ? 4'd0 : expected + 4'd1;
            check_output(expected);
        end

        // 4. Pause counting at a nonzero value.
        @(negedge clk);
        valid_count = 0;

        repeat (5) begin
            @(posedge clk);
            #1 check_output(expected);
        end

        // 5. Resume counting from the held value.
        @(negedge clk);
        valid_count = 1;

        repeat (3) begin
            @(posedge clk);
            #1;
            expected = (expected == 4'd11)
                       ? 4'd0 : expected + 4'd1;
            check_output(expected);
        end

        // 6. Assert reset asynchronously during operation.
        @(negedge clk);
        rst_n = 0;
        #1;
        expected = 0;
        check_output(expected);

        @(negedge clk);
        rst_n = 1;
        valid_count = 0;

        repeat (2) begin
            @(posedge clk);
            #1 check_output(4'd0);
        end

        $display(
            "===========Your Design Passed=========== checks=%0d",
            checks
        );
        $finish;
    end

    initial begin
        #2000;
        $fatal(1, "FAIL: testbench watchdog timeout");
    end

endmodule
