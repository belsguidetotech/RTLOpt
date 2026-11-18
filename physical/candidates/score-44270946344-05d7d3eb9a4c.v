module fsm (
    input clk,
    input rst_n,
    input start,
    input [7:0] data_in,
    output reg [7:0] data_out,
    output reg done
);

localparam [8:0] S_IDLE  = 9'b000000001;
localparam [8:0] S_START = 9'b000000010;
localparam [8:0] S_READ  = 9'b000000100;
localparam [8:0] S_PROC1 = 9'b000001000;
localparam [8:0] S_PROC2 = 9'b000010000;
localparam [8:0] S_PROC3 = 9'b000100000;
localparam [8:0] S_WAIT  = 9'b001000000;
localparam [8:0] S_DONE  = 9'b010000000;
localparam [8:0] S_ERROR = 9'b100000000;

reg [8:0] state, next_state;

always @(*) begin
    next_state = S_IDLE;
    data_out   = 8'h00;
    done       = 1'b0;

    case (state)
        S_IDLE: begin
            next_state = start ? S_START : S_IDLE;
        end
        S_START: begin
            next_state = data_in[0] ? S_READ : S_ERROR;
        end
        S_READ: begin
            next_state = (data_in[3:1] == 3'b101) ? S_PROC1 : S_WAIT;
            data_out   = data_in;
        end
        S_PROC1: begin
            next_state = S_PROC2;
            data_out   = data_in + 8'h01;
        end
        S_PROC2: begin
            next_state = data_in[7] ? S_PROC3 : S_WAIT;
            data_out   = data_in << 1;
        end
        S_PROC3: begin
            next_state = S_DONE;
            data_out   = data_in ^ 8'hFF;
        end
        S_WAIT: begin
            next_state = data_in[4] ? S_READ : S_WAIT;
        end
        S_DONE: begin
            next_state = S_IDLE;
            data_out   = data_in;
            done       = 1'b1;
        end
        S_ERROR: begin
            next_state = (data_in[2:0] == 3'b111) ? S_IDLE : S_ERROR;
            data_out   = 8'hEE;
        end
        default: begin
            next_state = S_IDLE;
        end
    endcase
end

always @(posedge clk or negedge rst_n) begin
    if (!rst_n)
        state <= S_IDLE;
    else
        state <= next_state;
end

endmodule
