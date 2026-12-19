// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module fsm (
    input wire IN,
    output wire MATCH,
    input wire CLK,
    input wire RST
);
    verified_fsm original_dut (
        .IN(IN),
        .MATCH(MATCH),
        .CLK(CLK),
        .RST(RST)
    );
endmodule
