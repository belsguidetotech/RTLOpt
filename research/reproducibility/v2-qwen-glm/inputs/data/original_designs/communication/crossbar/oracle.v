`timescale 1ns/1ps
module crossbar_tb;
    reg [3:0] in_valid,out_ready; reg [7:0] in_dst; reg [31:0] in_data;
    wire [3:0] in_ready,out_valid; wire [31:0] out_data;
    crossbar dut(in_valid,in_dst,in_data,out_ready,in_ready,out_valid,out_data);
    integer v,d,r,i,o; reg [3:0] er,ev; reg [31:0] ed;
    initial begin
        for(v=0;v<16;v=v+1) for(d=0;d<256;d=d+1) for(r=0;r<16;r=r+1) begin
            in_valid=v; in_dst=d; out_ready=r; in_data=32'hd4c3b2a1 ^ (d*32'h01010101);
            er=0; ev=0; ed=0;
            for(i=0;i<4;i=i+1) if(in_valid[i]) begin
                o=(d>>(2*i))&3;
                if(!ev[o]) begin ev[o]=1; er[i]=out_ready[o]; ed[8*o+:8]=in_data[8*i+:8]; end
            end
            #1;
            if(in_ready!==er || out_valid!==ev || out_data!==ed) $fatal(1,"crossbar mismatch");
        end
        $display("RTLRECIPE_CROSSBAR_PASS"); $finish;
    end
endmodule
