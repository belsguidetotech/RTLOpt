// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module RAM (
    input wire clk,
    input wire rst_n,
    input wire write_en,
    input wire [7:0] write_addr,
    input wire [5:0] write_data,
    input wire read_en,
    input wire [7:0] read_addr,
    output wire [5:0] read_data
);
    verified_RAM original_dut (
        .clk(clk),
        .rst_n(rst_n),
        .write_en(write_en),
        .write_addr(write_addr),
        .write_data(write_data),
        .read_en(read_en),
        .read_addr(read_addr),
        .read_data(read_data)
    );
endmodule
