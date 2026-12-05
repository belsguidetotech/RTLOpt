`timescale 1ns/1ps
module noc_router(input wire clk,rst,input wire [2:0] in_valid,
    input wire [23:0] in_data,input wire [5:0] in_dst,input wire [2:0] out_ready,
    output wire [2:0] in_ready,output reg [2:0] out_valid,
    output reg [23:0] out_data,output reg [5:0] out_dst);
    reg [2:0] occupied,drain;
    reg [7:0] payload[0:2]; reg [1:0] dst[0:2];
    integer i,o,k; reg [1:0] route;
    assign in_ready=~occupied;
    always @* begin
        drain=0; out_valid=0; out_data=0; out_dst=0; route=0;
        for(o=0;o<3;o=o+1) for(i=0;i<3;i=i+1) begin
            if(dst[i]==0) route=0; else if(dst[i]==1) route=1; else route=2;
            if(occupied[i] && route==o && !out_valid[o]) begin
                out_valid[o]=1; out_data[8*o+:8]=payload[i]; out_dst[2*o+:2]=dst[i]; drain[i]=out_ready[o];
            end
        end
    end
    always @(posedge clk) begin
        if(rst) begin occupied<=0; for(k=0;k<3;k=k+1) begin payload[k]<=0; dst[k]<=0; end end
        else for(k=0;k<3;k=k+1) begin
            if(occupied[k]) begin if(drain[k]) occupied[k]<=0; end
            else if(in_valid[k]) begin occupied[k]<=1; payload[k]<=in_data[8*k+:8]; dst[k]<=in_dst[2*k+:2]; end
        end
    end
endmodule
