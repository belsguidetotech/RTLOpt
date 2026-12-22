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

// IDLE is encoded as all zeros; S1..S4 are one-hot in bits [0..3]
reg [3:0] state;
wire [3:0] state_n;

assign state_n[0] = data_in & ~state[2];
assign state_n[1] = ~data_in & (state[0] | state[3]);
assign state_n[2] = ~data_in & state[1];
assign state_n[3] = data_in & state[2];

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        state <= 4'b0000;
    end
    else begin
        state <= state_n;
    end
end

assign sequence_detected = state[3];

endmodule
