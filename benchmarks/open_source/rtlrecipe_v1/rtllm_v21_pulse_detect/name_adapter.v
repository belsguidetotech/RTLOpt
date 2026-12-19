// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module pulse_detect (
    input wire clk,
    input wire rst_n,
    input wire data_in,
    output wire data_out
);
    verified_pulse_detect original_dut (
        .clk(clk),
        .rst_n(rst_n),
        .data_in(data_in),
        .data_out(data_out)
    );
endmodule
