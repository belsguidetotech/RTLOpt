module verified_calendar(CLK,RST,Hours,Mins,Secs);
input CLK,RST;
output [5:0] Hours,Mins,Secs;
reg [5:0] Hours,Mins,Secs;

// Secs prefix and terminal decode (==59 : 111011)
wire s_p2 = Secs[0] & Secs[1];
wire s_p3 = s_p2 & Secs[2];
wire s_p4 = s_p3 & Secs[3];
wire s_p5 = s_p4 & Secs[4];
wire sec_wrap = s_p2 & ~Secs[2] & Secs[3] & Secs[4] & Secs[5];

wire [5:0] s_nxt;
assign s_nxt[0] = ~Secs[0];
assign s_nxt[1] = Secs[1] ^ Secs[0];
assign s_nxt[2] = (Secs[2] ^ s_p2) & ~sec_wrap;
assign s_nxt[3] = (Secs[3] ^ s_p3) & ~sec_wrap;
assign s_nxt[4] = (Secs[4] ^ s_p4) & ~sec_wrap;
assign s_nxt[5] = (Secs[5] ^ s_p5) & ~sec_wrap;

// Mins prefix and terminal decode (==59 : 111011)
wire m_p2 = Mins[0] & Mins[1];
wire m_p3 = m_p2 & Mins[2];
wire m_p4 = m_p3 & Mins[3];
wire m_p5 = m_p4 & Mins[4];
wire min_end = m_p2 & ~Mins[2] & Mins[3] & Mins[4] & Mins[5];

wire [5:0] m_nxt;
assign m_nxt[0] = ~Mins[0];
assign m_nxt[1] = Mins[1] ^ Mins[0];
assign m_nxt[2] = (Mins[2] ^ m_p2) & ~min_end;
assign m_nxt[3] = (Mins[3] ^ m_p3) & ~min_end;
assign m_nxt[4] = (Mins[4] ^ m_p4) & ~min_end;
assign m_nxt[5] = (Mins[5] ^ m_p5) & ~min_end;

wire min_wrap = sec_wrap & min_end;

// Hours prefix and terminal decode (==23 : 010111)
wire h_p2 = Hours[0] & Hours[1];
wire h_p3 = h_p2 & Hours[2];
wire h_p4 = h_p3 & Hours[3];
wire h_p5 = h_p4 & Hours[4];
wire hour_end = h_p3 & ~Hours[3] & Hours[4] & ~Hours[5];

wire [5:0] h_nxt;
assign h_nxt[0] = ~Hours[0];
assign h_nxt[1] = Hours[1] ^ Hours[0];
assign h_nxt[2] = Hours[2] ^ h_p2;
assign h_nxt[3] = (Hours[3] ^ h_p3) & ~hour_end;
assign h_nxt[4] = (Hours[4] ^ h_p4) & ~hour_end;
assign h_nxt[5] = Hours[5] ^ h_p5;

always@(posedge CLK or posedge RST) begin
	if (RST)
		Secs <= 6'd0;
	else
		Secs <= s_nxt;
end

always@(posedge CLK or posedge RST) begin
	if (RST)
		Mins <= 6'd0;
	else if (sec_wrap)
		Mins <= m_nxt;
end

always@(posedge CLK or posedge RST) begin
	if (RST)
		Hours <= 6'd0;
	else if (min_wrap)
		Hours <= h_nxt;
end

endmodule
