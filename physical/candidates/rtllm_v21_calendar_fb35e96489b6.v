module verified_calendar(CLK,RST,Hours,Mins,Secs);
input CLK,RST;
output [5:0] Hours,Mins,Secs;
reg [5:0] Hours,Mins,Secs;

reg [5:0] next_Hours, next_Mins, next_Secs;

always @(posedge CLK or posedge RST) begin
	if (RST) begin
		Hours <= 0;
		Mins <= 0;
		Secs <= 0;
	end else begin
		Hours <= next_Hours;
		Mins <= next_Mins;
		Secs <= next_Secs;
	end
end

always @(*) begin
	next_Secs = Secs;
	next_Mins = Mins;
	next_Hours = Hours;

	if (Secs == 59) begin
		next_Secs = 0;
		if (Mins == 59) begin
			next_Mins = 0;
			if (Hours == 23)
				next_Hours = 0;
			else
				next_Hours = Hours + 1;
		end else
			next_Mins = Mins + 1;
	end else
		next_Secs = Secs + 1;
end

endmodule
