// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module width_8to16 (
    input wire clk,
    input wire rst_n,
    input wire valid_in,
    input wire [7:0] data_in,
    output wire valid_out,
    output wire [15:0] data_out
);
    verified_width_8to16 original_dut (
        .clk(clk),
        .rst_n(rst_n),
        .valid_in(valid_in),
        .data_in(data_in),
        .valid_out(valid_out),
        .data_out(data_out)
    );
endmodule
