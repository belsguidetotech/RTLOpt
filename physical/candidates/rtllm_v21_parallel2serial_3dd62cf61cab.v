`timescale 1ns/1ns
module verified_parallel2serial(
	input wire clk  ,
	input wire rst_n  ,
	input wire [3:0]d ,
	output wire valid_out ,
	output wire dout
	);

reg [3:0] data = 'd0;
reg [1:0] cnt;
reg valid;

wire last;

assign last = cnt[1] & cnt[0];
assign dout = data[3];
assign valid_out = valid;

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        data  <= 'd0;
        cnt   <= 'd0;
        valid <= 1'b0;
    end
    else begin
        cnt   <= {cnt[1] ^ cnt[0], ~cnt[0]};
        valid <= last;
        if (last) begin
            data <= d;
        end
        else begin
            data <= {data[2:0], data[3]};
        end
    end
end

endmodule
