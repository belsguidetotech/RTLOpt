`timescale 1ns/1ns
module verified_edge_detect(
	input clk,
	input rst_n,
	input a,
	
	output reg rise,
	output reg down
);
	reg a0;
	reg e;

	always @(posedge clk or negedge rst_n) begin
		if (~rst_n) begin
			a0 <= 1'b0;
			e  <= 1'b0;
		end
		else begin
			a0 <= a;
			e  <= a ^ a0;
		end
	end

	always @* begin
		rise = e & a0;
		down = e & ~a0;
	end
endmodule
