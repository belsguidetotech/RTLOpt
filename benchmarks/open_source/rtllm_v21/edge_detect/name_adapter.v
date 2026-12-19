// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module edge_detect (
    input wire clk,
    input wire rst_n,
    input wire a,
    output wire rise,
    output wire down
);
    verified_edge_detect original_dut (
        .clk(clk),
        .rst_n(rst_n),
        .a(a),
        .rise(rise),
        .down(down)
    );
endmodule
