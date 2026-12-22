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

// Reduced encoding: 00 = A (initial), 01 = B (previous data was 0), 10 = C (saw 01)
reg q1, q0;

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        q1 <= 1'b0;
        q0 <= 1'b0;
    end else begin
        q1 <= data_in & q0;
        q0 <= ~data_in;
    end
end

always @(*) begin
    data_out = rst_n & q1 & ~data_in;
end

endmodule
