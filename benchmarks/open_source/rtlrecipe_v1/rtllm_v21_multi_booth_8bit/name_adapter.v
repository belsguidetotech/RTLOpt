// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module multi_booth_8bit (
    output wire [15:0] p,
    output wire rdy,
    input wire clk,
    input wire reset,
    input wire [7:0] a,
    input wire [7:0] b
);
    verified_multi_booth_8bit original_dut (
        .p(p),
        .rdy(rdy),
        .clk(clk),
        .reset(reset),
        .a(a),
        .b(b)
    );
endmodule
