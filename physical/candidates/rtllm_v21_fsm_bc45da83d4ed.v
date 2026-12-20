module verified_fsm(IN,MATCH,CLK,RST);
input IN,CLK,RST;
output reg MATCH;

reg [2:0] ST_cr,ST_nt;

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

// Flattened AND-OR structure for state transitions
always@(*) begin
    ST_nt = s0; // default case
    
    // State s0
    if (ST_cr == s0) begin
        if (IN == 0)
            ST_nt = s0;
        else
            ST_nt = s1;
    end
    
    // State s1
    if (ST_cr == s1) begin
        if (IN == 0)
            ST_nt = s2;
        else
            ST_nt = s1;
    end
    
    // State s2
    if (ST_cr == s2) begin
        if (IN == 0)
            ST_nt = s3;
        else
            ST_nt = s1;
    end
    
    // State s3
    if (ST_cr == s3) begin
        if (IN == 0)
            ST_nt = s0;
        else
            ST_nt = s4;
    end
    
    // State s4
    if (ST_cr == s4) begin
        if (IN == 0)
            ST_nt = s2;
        else
            ST_nt = s5;
    end
    
    // State s5
    if (ST_cr == s5) begin
        if (IN == 0)
            ST_nt = s2;
        else
            ST_nt = s1;
    end
end

always@(*) begin
        if(RST)
                MATCH  <= 0;
        else if (ST_cr == s4 && IN == 1)
                MATCH  <= 1;
	else 
		MATCH  <= 0;
end

endmodule
