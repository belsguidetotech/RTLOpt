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

// r = previous sampled data_in was 1, or no data seen since reset
// q1 = saw "01" pattern
reg q1, r;

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        r  <= 1'b1;
        q1 <= 1'b0;
    end else begin
        r  <= data_in;
        q1 <= data_in & ~r;
    end
end

always @(*) begin
    data_out = rst_n & q1 & ~data_in;
end

endmodule
