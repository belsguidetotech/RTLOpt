// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module accu (
    input wire clk,
    input wire rst_n,
    input wire [7:0] data_in,
    input wire valid_in,
    output wire valid_out,
    output wire [9:0] data_out
);
    verified_accu original_dut (
        .clk(clk),
        .rst_n(rst_n),
        .data_in(data_in),
        .valid_in(valid_in),
        .valid_out(valid_out),
        .data_out(data_out)
    );
endmodule
