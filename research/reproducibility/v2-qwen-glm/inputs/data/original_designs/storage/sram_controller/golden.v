`timescale 1ns/1ps
module sram_controller(input wire clk,rst,req_valid,req_write,
    input wire [7:0] req_addr,input wire [15:0] req_wdata,
    output wire req_ready,mem_valid,output reg mem_write,
    output reg [7:0] mem_addr,output reg [15:0] mem_wdata,
    input wire mem_ready,input wire [15:0] mem_rdata,
    output wire rsp_valid,output reg [15:0] rsp_data,input wire rsp_ready);
    localparam IDLE=2'd0,ACCESS=2'd1,RESPONSE=2'd2;
    reg [1:0] state;
    assign req_ready=(state==IDLE);
    assign mem_valid=(state==ACCESS);
    assign rsp_valid=(state==RESPONSE);
    always @(posedge clk) begin
        if(rst) begin state<=IDLE; mem_write<=0; mem_addr<=0; mem_wdata<=0; rsp_data<=0; end
        else case(state)
            IDLE: if(req_valid) begin mem_write<=req_write; mem_addr<=req_addr; mem_wdata<=req_wdata; state<=ACCESS; end
            ACCESS: if(mem_ready) begin rsp_data<=mem_write?16'd0:mem_rdata; state<=RESPONSE; end
            RESPONSE: if(rsp_ready) state<=IDLE;
            default: state<=IDLE;
        endcase
    end
endmodule
