module fsm (
    input clk,
    input rst_n,
    input start,
    input [7:0] data_in,
    output reg [7:0] data_out,
    output reg done
);

// Binary state encoding (4 bits for up to 16 states)
localparam [3:0] S_IDLE  = 4'd0;
localparam [3:0] S_START = 4'd1;
localparam [3:0] S_READ  = 4'd2;
localparam [3:0] S_PROC1 = 4'd3;
localparam [3:0] S_PROC2 = 4'd4;
localparam [3:0] S_PROC3 = 4'd5;
localparam [3:0] S_WAIT  = 4'd6;
localparam [3:0] S_DONE  = 4'd7;
localparam [3:0] S_ERROR = 4'd8;

reg [3:0] state, next_state;

// One-hot decode signals for output logic (shared with next-state logic)
wire s_idle, s_start, s_read, s_proc1, s_proc2, s_proc3, s_wait, s_done, s_error;
assign s_idle  = (state == S_IDLE);
assign s_start = (state == S_START);
assign s_read  = (state == S_READ);
assign s_proc1 = (state == S_PROC1);
assign s_proc2 = (state == S_PROC2);
assign s_proc3 = (state == S_PROC3);
assign s_wait  = (state == S_WAIT);
assign s_done  = (state == S_DONE);
assign s_error = (state == S_ERROR);

// Next-state logic using compact one-hot decoder + shared-condition mux tree
always @(*) begin
    next_state = S_IDLE; // Default
    if (s_idle) begin
        next_state = start ? S_START : S_IDLE;
    end else if (s_start) begin
        next_state = data_in[0] ? S_READ : S_ERROR;
    end else if (s_read) begin
        next_state = (data_in[3:1] == 3'b101) ? S_PROC1 : S_WAIT;
    end else if (s_proc1) begin
        next_state = S_PROC2;
    end else if (s_proc2) begin
        next_state = data_in[7] ? S_PROC3 : S_WAIT;
    end else if (s_proc3) begin
        next_state = S_DONE;
    end else if (s_wait) begin
        next_state = data_in[4] ? S_READ : S_WAIT;
    end else if (s_done) begin
        next_state = S_IDLE;
    end else if (s_error) begin
        next_state = (data_in[2:0] == 3'b111) ? S_IDLE : S_ERROR;
    end else begin
        next_state = S_IDLE;
    end
end

// Output logic using one-hot decode signals
always @(*) begin
    data_out = 8'h00;
    done = 1'b0;
    if (s_read) begin
        data_out = data_in;
    end else if (s_proc1) begin
        data_out = data_in + 8'h01;
    end else if (s_proc2) begin
        data_out = data_in << 1;
    end else if (s_proc3) begin
        data_out = data_in ^ 8'hFF;
    end else if (s_done) begin
        data_out = data_in;
        done = 1'b1;
    end else if (s_error) begin
        data_out = 8'hEE;
    end
end

// State register
always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        state <= S_IDLE;
    end else begin
        state <= next_state;
    end
end

endmodule
