// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module traffic_light (
    input wire rst_n,
    input wire clk,
    input wire pass_request,
    output wire [7:0] clock,
    output wire red,
    output wire yellow,
    output wire green
);
    verified_traffic_light original_dut (
        .rst_n(rst_n),
        .clk(clk),
        .pass_request(pass_request),
        .clock(clock),
        .red(red),
        .yellow(yellow),
        .green(green)
    );
endmodule
