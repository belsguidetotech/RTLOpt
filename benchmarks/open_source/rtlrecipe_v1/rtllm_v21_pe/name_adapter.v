// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module pe (
    input wire clk,
    input wire rst,
    input wire [31:0] a,
    input wire [31:0] b,
    output wire [31:0] c
);
    verified_pe original_dut (
        .clk(clk),
        .rst(rst),
        .a(a),
        .b(b),
        .c(c)
    );
endmodule
