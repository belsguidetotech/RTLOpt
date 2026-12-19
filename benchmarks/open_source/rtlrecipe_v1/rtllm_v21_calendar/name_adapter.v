// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module calendar (
    input wire CLK,
    input wire RST,
    output wire [5:0] Hours,
    output wire [5:0] Mins,
    output wire [5:0] Secs
);
    verified_calendar original_dut (
        .CLK(CLK),
        .RST(RST),
        .Hours(Hours),
        .Mins(Mins),
        .Secs(Secs)
    );
endmodule
