`timescale 1ns/1ps
module noc_router_tb;
    reg clk=0,rst=0; reg [2:0] in_valid=0,out_ready=0;
    reg [23:0] in_data=0; reg [5:0] in_dst=0;
    wire [2:0] in_ready,out_valid; wire [23:0] out_data; wire [5:0] out_dst;
    noc_router dut(clk,rst,in_valid,in_data,in_dst,out_ready,in_ready,out_valid,out_data,out_dst);
    always #5 clk=~clk;
    reg [2:0] full=0,ev,drain; reg [7:0] words[0:2]; reg [1:0] dest[0:2];
    reg [23:0] ed; reg [5:0] ex; integer j,k,dir;
    task observe;
        begin
            ev=0; ed=0; ex=0; drain=0;
            for(k=0;k<3;k=k+1) if(full[k]) begin
                dir=(dest[k]>1)?2:dest[k];
                if(!ev[dir]) begin ev[dir]=1; ed[8*dir+:8]=words[k]; ex[2*dir+:2]=dest[k]; drain[k]=out_ready[dir]; end
            end
            if(in_ready!==~full || out_valid!==ev || out_data!==ed || out_dst!==ex) $fatal(1,"router mismatch");
        end
    endtask
    task step;
        input reset; input [2:0] iv,ordy; input [23:0] data; input [5:0] dsts;
        begin
            @(negedge clk); rst=reset; in_valid=iv; out_ready=ordy; in_data=data; in_dst=dsts;
            #1; if(!reset) observe;
            if(reset) begin full=0; for(k=0;k<3;k=k+1) begin words[k]=0; dest[k]=0; end end
            else for(k=0;k<3;k=k+1) begin
                if(full[k]) begin if(drain[k]) full[k]=0; end
                else if(iv[k]) begin full[k]=1; words[k]=data[8*k+:8]; dest[k]=dsts[2*k+:2]; end
            end
            @(posedge clk); #1; observe;
        end
    endtask
    initial begin
        step(1,0,0,0,0); step(0,7,0,24'habcdef,6'b010101);
        step(0,7,2,24'h123456,0); step(0,0,2,0,0); step(0,0,7,0,0);
        for(j=0;j<1024;j=j+1) step(j%149==0,j*3+1,j/3,j*197531,j*7+j/8);
        for(j=0;j<6;j=j+1) step(0,0,7,0,0);
        $display("RTLRECIPE_NOC_ROUTER_PASS"); $finish;
    end
endmodule
