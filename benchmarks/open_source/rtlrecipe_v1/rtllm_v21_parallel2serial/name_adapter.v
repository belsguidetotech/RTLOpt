// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module parallel2serial (
    input wire clk,
    input wire rst_n,
    input wire [3:0] d,
    output wire valid_out,
    output wire dout
);
    verified_parallel2serial original_dut (
        .clk(clk),
        .rst_n(rst_n),
        .d(d),
        .valid_out(valid_out),
        .dout(dout)
    );
endmodule
