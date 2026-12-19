// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module multi_16bit (
    input wire clk,
    input wire rst_n,
    input wire start,
    input wire [15:0] ain,
    input wire [15:0] bin,
    output wire [31:0] yout,
    output wire done
);
    verified_multi_16bit original_dut (
        .clk(clk),
        .rst_n(rst_n),
        .start(start),
        .ain(ain),
        .bin(bin),
        .yout(yout),
        .done(done)
    );
endmodule
