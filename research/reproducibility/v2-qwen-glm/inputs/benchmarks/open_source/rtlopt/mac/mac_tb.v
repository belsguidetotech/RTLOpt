`timescale 1ns/1ps
// Independent cycle-accurate self-checking RTLRecipe MAC testbench.
// Models observable pipeline latency; does not compare against mac_ref.
module rtlopt_mac_tb;
    reg clk = 1'b0;
    reg reset = 1'b1;
    reg signed [7:0] a = 8'sd0;
    reg signed [7:0] b = 8'sd0;
    wire signed [15:0] z;
    mac dut (.clk(clk), .reset(reset), .a(a), .b(b), .z(z));
    always #5 clk = ~clk;

    reg signed [7:0] prev_a, prev_b;
    reg signed [15:0] prev_product, prev_acc, expected_z;
    integer observed_cycles = 0;
    integer checks = 0;
    integer i;
    reg [31:0] rng = 32'hc0de2711;

    // Independent reference recurrence. Nonblocking assignments deliberately
    // use the *previous* values of earlier pipeline stages.
    always @(posedge clk) begin
        prev_a <= a;
        prev_b <= b;
        prev_product <= prev_a * prev_b;
        if (reset)
            prev_acc <= 16'sd0;
        else
            prev_acc <= prev_acc + prev_product;
        expected_z <= prev_acc;
        observed_cycles <= observed_cycles + 1;
        #1;
        if (observed_cycles >= 5) begin
            if (z !== expected_z) begin
                $display("MAC_MISMATCH cycle=%0d reset=%b a=%0d b=%0d got=%0d want=%0d",
                    observed_cycles, reset, a, b, z, expected_z);
                $fatal(1, "MAC behavior mismatch");
            end
            checks = checks + 1;
        end
    end

    initial begin
        // Allow reset and pipeline fill; signals change only at falling edges.
        repeat (7) @(negedge clk);
        reset = 1'b0;
        for (i = 0; i < 256; i = i + 1) begin
            @(negedge clk);
            rng = {rng[30:0], rng[31] ^ rng[21] ^ rng[1] ^ rng[0]};
            a = rng[7:0];
            b = rng[15:8];
            if (i % 47 == 0) begin a = -8'sd128; b = 8'sd127; end
            if (i % 53 == 0) begin a = 8'sd0; b = -8'sd1; end
            reset = (i == 80 || i == 160);
        end
        @(negedge clk); reset = 1'b0; a = 8'sd0; b = 8'sd0;
        repeat (6) @(negedge clk);
        if (checks < 200) $fatal(1, "Insufficient MAC checks");
        $display("RTLRECIPE_MAC_PASS checks=%0d", checks);
        $finish;
    end
    initial begin #4000; $fatal(1, "MAC simulation timeout"); end
endmodule
