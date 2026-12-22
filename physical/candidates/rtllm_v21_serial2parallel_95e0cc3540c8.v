module serial2parallel(
	input clk,
	input rst_n,
	input din_serial,
	input din_valid,
	output reg [7:0] dout_parallel,
	output reg dout_valid
);

	reg [7:0] din_tmp;
	reg [3:0] cnt;

	wire is8;
	wire run;
	wire shift_en;
	wire [3:0] cnt_inc;

	assign is8 = cnt[3] & ~cnt[2] & ~cnt[1] & ~cnt[0];
	assign run = din_valid & ~is8;
	assign shift_en = din_valid & ~cnt[3];
	assign cnt_inc = cnt + 4'd1;

	always @(posedge clk or negedge rst_n) begin
		if (!rst_n)
			cnt <= 4'b0;
		else
			cnt <= {4{run}} & cnt_inc;
	end

	always @(posedge clk or negedge rst_n) begin
		if (!rst_n)
			din_tmp <= 8'b0;
		else if (shift_en)
			din_tmp <= {din_tmp[6:0], din_serial};
	end

	always @(posedge clk or negedge rst_n) begin
		if (!rst_n)
			dout_valid <= 1'b0;
		else
			dout_valid <= is8;
	end

	always @(posedge clk or negedge rst_n) begin
		if (!rst_n)
			dout_parallel <= 8'b0;
		else if (is8)
			dout_parallel <= din_tmp;
	end

endmodule
