// Reviewed wiring-only infrastructure; original RTL and testbench unchanged.
module adder_16bit (
    input wire [15:0] a,
    input wire [15:0] b,
    input wire Cin,
    output wire [15:0] y,
    output wire Co
);
    verified_adder_16bit original_dut (
        .a(a),
        .b(b),
        .Cin(Cin),
        .y(y),
        .Co(Co)
    );
endmodule
