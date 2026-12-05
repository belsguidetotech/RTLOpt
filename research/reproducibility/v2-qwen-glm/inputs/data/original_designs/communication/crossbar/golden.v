`timescale 1ns/1ps
module crossbar(input wire [3:0] in_valid,input wire [7:0] in_dst,
    input wire [31:0] in_data,input wire [3:0] out_ready,
    output reg [3:0] in_ready,out_valid,output reg [31:0] out_data);
    integer o,i;
    always @* begin
        in_ready=0; out_valid=0; out_data=0;
        for(o=0;o<4;o=o+1) begin
            for(i=0;i<4;i=i+1) begin
                if(in_valid[i] && in_dst[2*i+:2]==o && !out_valid[o]) begin
                    out_valid[o]=1; out_data[8*o+:8]=in_data[8*i+:8];
                    in_ready[i]=out_ready[o];
                end
            end
        end
    end
endmodule
