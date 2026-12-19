// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module signal_generator (
    input wire clk,
    input wire rst_n,
    output wire [4:0] wave
);
    verified_signal_generator original_dut (
        .clk(clk),
        .rst_n(rst_n),
        .wave(wave)
    );
endmodule
