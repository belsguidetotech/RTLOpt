`timescale 1ns/1ps
module sram_controller_tb;
    reg clk=0,rst=0,req_valid=0,req_write=0,mem_ready=0,rsp_ready=0;
    reg [7:0] req_addr=0; reg [15:0] req_wdata=0,mem_rdata=0;
    wire req_ready,mem_valid,mem_write,rsp_valid;
    wire [7:0] mem_addr; wire [15:0] mem_wdata,rsp_data;
    sram_controller dut(clk,rst,req_valid,req_write,req_addr,req_wdata,req_ready,mem_valid,mem_write,mem_addr,mem_wdata,mem_ready,mem_rdata,rsp_valid,rsp_data,rsp_ready);
    always #5 clk=~clk;
    integer i, phase; reg ew; reg [7:0] ea; reg [15:0] ed,er;
    task step;
        input reset,rv,rw,mr,sr; input [7:0] addr; input [15:0] wd,rd;
        begin
            @(negedge clk); rst=reset; req_valid=rv; req_write=rw; mem_ready=mr; rsp_ready=sr; req_addr=addr; req_wdata=wd; mem_rdata=rd;
            if(reset) begin phase=0; ew=0; ea=0; ed=0; er=0; end
            else if(phase==0 && rv) begin ew=rw; ea=addr; ed=wd; phase=1; end
            else if(phase==1 && mr) begin er=ew?0:rd; phase=2; end
            else if(phase==2 && sr) phase=0;
            @(posedge clk); #1;
            if(req_ready!==(phase==0) || mem_valid!==(phase==1) || rsp_valid!==(phase==2) || mem_write!==ew || mem_addr!==ea || mem_wdata!==ed || rsp_data!==er) $fatal(1,"SRAM controller mismatch");
        end
    endtask
    initial begin
        step(1,0,0,0,0,0,0,0); step(0,1,0,0,0,3,5,0);
        step(0,1,1,0,0,7,9,12); step(0,0,0,1,0,0,0,16'hbeef);
        step(0,1,1,0,0,9,8,7); step(0,0,0,0,1,0,0,0);
        for(i=0;i<1024;i=i+1) step(i%131==0,i%3!=0,i%2,i%5==0,i%7==0,i*23,i*107,i*41);
        $display("RTLRECIPE_SRAM_CONTROLLER_PASS"); $finish;
    end
endmodule
