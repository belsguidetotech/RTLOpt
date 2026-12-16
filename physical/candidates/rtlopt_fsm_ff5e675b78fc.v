module fsm (
    input clk,
    input rst_n,
    input start,
    input [7:0] data_in,
    output reg [7:0] data_out,
    output reg done
);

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
wire [8:0] one_hot_state;

// One-hot decoder
assign one_hot_state[0] = (state == S_IDLE);
assign one_hot_state[1] = (state == S_START);
assign one_hot_state[2] = (state == S_READ);
assign one_hot_state[3] = (state == S_PROC1);
assign one_hot_state[4] = (state == S_PROC2);
assign one_hot_state[5] = (state == S_PROC3);
assign one_hot_state[6] = (state == S_WAIT);
assign one_hot_state[7] = (state == S_DONE);
assign one_hot_state[8] = (state == S_ERROR);

always @(*) begin
    next_state = S_IDLE; // Default
    if (one_hot_state[0]) begin // S_IDLE
        next_state = start ? S_START : S_IDLE;
    end else if (one_hot_state[1]) begin // S_START
        next_state = (data_in[0]) ? S_READ : S_ERROR;
    end else if (one_hot_state[2]) begin // S_READ
        next_state = (data_in[3:1] == 3'b101) ? S_PROC1 : S_WAIT;
    end else if (one_hot_state[3]) begin // S_PROC1
        next_state = S_PROC2;
    end else if (one_hot_state[4]) begin // S_PROC2
        next_state = (data_in[7]) ? S_PROC3 : S_WAIT;
    end else if (one_hot_state[5]) begin // S_PROC3
        next_state = S_DONE;
    end else if (one_hot_state[6]) begin // S_WAIT
        next_state = (data_in[4]) ? S_READ : S_WAIT;
    end else if (one_hot_state[7]) begin // S_DONE
        next_state = S_IDLE;
    end else if (one_hot_state[8]) begin // S_ERROR
        next_state = (data_in[2:0] == 3'b111) ? S_IDLE : S_ERROR;
    end else begin
        next_state = S_IDLE;
    end
end

always @(*) begin
    data_out = 8'h00;
    done = 1'b0;
    if (one_hot_state[2]) begin // S_READ
        data_out = data_in;
    end else if (one_hot_state[3]) begin // S_PROC1
        data_out = data_in + 8'h01;
    end else if (one_hot_state[4]) begin // S_PROC2
        data_out = data_in << 1;
    end else if (one_hot_state[5]) begin // S_PROC3
        data_out = data_in ^ 8'hFF;
    end else if (one_hot_state[7]) begin // S_DONE
        data_out = data_in;
        done = 1'b1;
    end else if (one_hot_state[8]) begin // S_ERROR
        data_out = 8'hEE;
    end
end

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        state <= S_IDLE;
    end else begin
        state <= next_state;
    end
end

endmodule
