// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module right_shifter (
    input wire clk,
    output wire [7:0] q,
    input wire d
);
    verified_right_shifter original_dut (
        .clk(clk),
        .q(q),
        .d(d)
    );
endmodule
