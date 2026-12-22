module verified_calendar(CLK,RST,Hours,Mins,Secs);
input CLK,RST;
output [5:0] Hours,Mins,Secs;
reg [5:0] Hours,Mins,Secs;

wire sec_wrap;
wire min_end;
wire min_wrap;
wire hour_end;

assign sec_wrap = (Secs == 6'd59);
assign min_end  = (Mins == 6'd59);
assign min_wrap = sec_wrap & min_end;
assign hour_end = (Hours == 6'd23);

always@(posedge CLK or posedge RST) begin
	if (RST)
		Secs <= 6'd0;
	else if (sec_wrap)
		Secs <= 6'd0;
	else
		Secs <= Secs + 6'd1;
end

always@(posedge CLK or posedge RST) begin
	if (RST)
		Mins <= 6'd0;
	else if (sec_wrap) begin
		if (min_end)
			Mins <= 6'd0;
		else
			Mins <= Mins + 6'd1;
	end
end

always@(posedge CLK or posedge RST) begin
	if (RST)
		Hours <= 6'd0;
	else if (min_wrap) begin
		if (hour_end)
			Hours <= 6'd0;
		else
			Hours <= Hours + 6'd1;
	end
end

endmodule
