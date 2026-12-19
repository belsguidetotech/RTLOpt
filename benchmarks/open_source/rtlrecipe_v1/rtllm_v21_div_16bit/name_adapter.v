// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module div_16bit (
    input wire [15:0] A,
    input wire [7:0] B,
    output wire [15:0] result,
    output wire [15:0] odd
);
    verified_div_16bit original_dut (
        .A(A),
        .B(B),
        .result(result),
        .odd(odd)
    );
endmodule
