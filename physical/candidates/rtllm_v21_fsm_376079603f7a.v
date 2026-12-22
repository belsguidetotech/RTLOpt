module verified_fsm(IN,MATCH,CLK,RST);
input IN,CLK,RST;
output reg MATCH;

reg [2:0] ST_cr;
wire [2:0] ST_nt;

parameter s0 = 3'b000;
parameter s1 = 3'b001;
parameter s2 = 3'b010;
parameter s3 = 3'b011;
parameter s4 = 3'b100;
parameter s5 = 3'b101;

always@(posedge CLK or posedge RST) begin
	if(RST)
		ST_cr <= s0;
	else
		ST_cr <= ST_nt;
end

assign ST_nt[2] = IN & ((ST_cr[2] & ~ST_cr[0]) | (ST_cr[1] & ST_cr[0]));
assign ST_nt[1] = ~IN & (ST_cr[2] | (ST_cr[1] ^ ST_cr[0]));
assign ST_nt[0] = IN ? ~(ST_cr[1] & ST_cr[0]) : (ST_cr[1] & ~ST_cr[0]);

always@(*) begin
	MATCH = ~RST & ST_cr[2] & ~ST_cr[1] & ~ST_cr[0] & IN;
end

endmodule
