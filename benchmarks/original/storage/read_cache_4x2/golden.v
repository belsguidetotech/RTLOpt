module read_cache_4x2 (
    input wire clk,rst,
    input wire req_valid,
    input wire [7:0] req_addr,
    output wire req_ready,
    output wire rsp_valid,
    output wire [15:0] rsp_data,
    input wire rsp_ready,
    output wire mem_req_valid,
    output wire [6:0] mem_req_addr,
    input wire mem_req_ready,
    input wire mem_rsp_valid,
    input wire [31:0] mem_rsp_data,
    output wire mem_rsp_ready
);
    localparam IDLE=2'd0, SEND=2'd1, WAIT_LINE=2'd2, RESP=2'd3;
    reg [1:0] state;
    reg [3:0] valid;
    reg [4:0] tags [0:3];
    reg [31:0] lines [0:3];
    reg [7:0] pending_addr;
    reg [15:0] response;
    integer i;
    wire [1:0] index = req_addr[2:1];
    wire [1:0] pending_index = pending_addr[2:1];
    assign req_ready=(state==IDLE);
    assign rsp_valid=(state==RESP);
    assign rsp_data=rsp_valid ? response : 16'd0;
    assign mem_req_valid=(state==SEND);
    assign mem_req_addr=mem_req_valid ? pending_addr[7:1] : 7'd0;
    assign mem_rsp_ready=(state==WAIT_LINE);
    always @(posedge clk) begin
        if (rst) begin
            state<=IDLE; valid<=0; pending_addr<=0; response<=0;
            for(i=0;i<4;i=i+1) begin tags[i]<=0; lines[i]<=0; end
        end else case(state)
            IDLE: if(req_valid) begin
                pending_addr<=req_addr;
                if(valid[index] && tags[index]==req_addr[7:3]) begin
                    response<=req_addr[0] ? lines[index][31:16] : lines[index][15:0];
                    state<=RESP;
                end else state<=SEND;
            end
            SEND: if(mem_req_ready) state<=WAIT_LINE;
            WAIT_LINE: if(mem_rsp_valid) begin
                valid[pending_index]<=1;
                tags[pending_index]<=pending_addr[7:3];
                lines[pending_index]<=mem_rsp_data;
                response<=pending_addr[0] ? mem_rsp_data[31:16] : mem_rsp_data[15:0];
                state<=RESP;
            end
            RESP: if(rsp_ready) state<=IDLE;
        endcase
    end
endmodule
