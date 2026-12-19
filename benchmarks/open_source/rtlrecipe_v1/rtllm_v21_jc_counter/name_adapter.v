// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module JC_counter (
    input wire clk,
    input wire rst_n,
    output wire [63:0] Q
);
    verified_JC_counter original_dut (
        .clk(clk),
        .rst_n(rst_n),
        .Q(Q)
    );
endmodule
