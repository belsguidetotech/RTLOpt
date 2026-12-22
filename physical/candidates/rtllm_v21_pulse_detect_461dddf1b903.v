`timescale 1ns/1ns

module verified_pulse_detect(    
    input clk,
    input rst_n,
    input data_in,
    output reg data_out
);

parameter s0 = 2'b00; // initial
parameter s1 = 2'b01; // 0, 00
parameter s2 = 2'b10; // 01
parameter s3 = 2'b11; // 010

// h1 = data_in delayed by one cycle, h2 = data_in delayed by two cycles
// Both reset to 1 so that h1 & ~h2 is 0 after reset
reg h1, h2;

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        h1 <= 1'b1;
        h2 <= 1'b1;
    end else begin
        h1 <= data_in;
        h2 <= h1;
    end
end

always @(*) begin
    data_out = rst_n & h1 & ~h2 & ~data_in;
end

endmodule
