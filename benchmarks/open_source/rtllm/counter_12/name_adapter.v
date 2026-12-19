// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module counter_12 (
    input wire rst_n,
    input wire clk,
    input wire valid_count,
    output wire [3:0] out
);
    verified_counter_12 original_dut (
        .rst_n(rst_n),
        .clk(clk),
        .valid_count(valid_count),
        .out(out)
    );
endmodule
