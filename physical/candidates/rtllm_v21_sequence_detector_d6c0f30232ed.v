module sequence_detector(
     input  clk,
     input  rst_n,
     input  data_in,
     output sequence_detected
     );

parameter        IDLE = 5'b00001;
parameter        S1   = 5'b00010;
parameter        S2   = 5'b00100;
parameter        S3   = 5'b01000;
parameter        S4   = 5'b10000;

// Class encoding x: IDLE=00, A (S1 or S4)=01, S2=10, S3=11
// q: registered Moore output, high when current state is S4
reg  [1:0] x;
reg        q;
wire [1:0] x_n;
wire       q_n;

assign q_n    = data_in & x[1] & x[0];
assign x_n[1] = ~data_in & (x[1] ^ x[0]);
assign x_n[0] = data_in | (x[1] & ~x[0]);

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        x <= 2'b00;
        q <= 1'b0;
    end
    else begin
        x <= x_n;
        q <= q_n;
    end
end

assign sequence_detected = q;

endmodule
