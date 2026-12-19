module fsm (
    input clk,
    input rst_n,
    input start,
    input [7:0] data_in,
    output reg [7:0] data_out,
    output reg done
);

localparam [3:0] E_IDLE  = 4'b0000;
localparam [3:0] E_START = 4'b0001;
localparam [3:0] E_READ  = 4'b0010;
localparam [3:0] E_PROC1 = 4'b0011;
localparam [3:0] E_PROC2 = 4'b0100;
localparam [3:0] E_PROC3 = 4'b0101;
localparam [3:0] E_WAIT  = 4'b0110;
localparam [3:0] E_DONE  = 4'b0111;
localparam [3:0] E_ERROR = 4'b1000;

localparam [8:0] S_IDLE  = 9'b000000001;
localparam [8:0] S_START = 9'b000000010;
localparam [8:0] S_READ  = 9'b000000100;
localparam [8:0] S_PROC1 = 9'b000001000;
localparam [8:0] S_PROC2 = 9'b000010000;
localparam [8:0] S_PROC3 = 9'b000100000;
localparam [8:0] S_WAIT  = 9'b001000000;
localparam [8:0] S_DONE  = 9'b010000000;
localparam [8:0] S_ERROR = 9'b100000000;

reg [3:0] state, next_state;

// Decoder to map encoded state back to 9-bit state values
wire [8:0] decoded_state;
assign decoded_state = (state == E_IDLE)  ? S_IDLE  :
                       (state == E_START) ? S_START :
                       (state == E_READ)  ? S_READ  :
                       (state == E_PROC1) ? S_PROC1 :
                       (state == E_PROC2) ? S_PROC2 :
                       (state == E_PROC3) ? S_PROC3 :
                       (state == E_WAIT)  ? S_WAIT  :
                       (state == E_DONE)  ? S_DONE  :
                       (state == E_ERROR) ? S_ERROR :
                                            S_IDLE;

always @(*) begin
    next_state = E_IDLE; // Default
    case (state)
        E_IDLE:  next_state = start ? E_START : E_IDLE;
        E_START: next_state = (data_in[0]) ? E_READ : E_ERROR;
        E_READ:  next_state = (data_in[3:1] == 3'b101) ? E_PROC1 : E_WAIT;
        E_PROC1: next_state = E_PROC2;
        E_PROC2: next_state = (data_in[7]) ? E_PROC3 : E_WAIT;
        E_PROC3: next_state = E_DONE;
        E_WAIT:  next_state = (data_in[4]) ? E_READ : E_WAIT;
        E_DONE:  next_state = E_IDLE;
        E_ERROR: next_state = (data_in[2:0] == 3'b111) ? E_IDLE : E_ERROR;
        default: next_state = E_IDLE;
    endcase
end

always @(*) begin
    {data_out, done} = {8'h00, 1'b0};
    case (decoded_state)
        S_READ:  data_out = data_in;
        S_PROC1: data_out = data_in + 8'h01;
        S_PROC2: data_out = data_in << 1;
        S_PROC3: data_out = data_in ^ 8'hFF;
        S_DONE:  {data_out, done} = {data_in, 1'b1};
        S_ERROR: data_out = 8'hEE;
    endcase
end

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        state <= E_IDLE;
    end else begin
        state <= next_state;
    end
end

endmodule
