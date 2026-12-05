`timescale 1ns/1ps
module address_generator_tb;
    reg clk=0,rst=0,start=0,advance=0;
    reg [15:0] base=0,row_stride=0,col_stride=0; reg [3:0] rows=0,cols=0;
    wire valid,done; wire [15:0] addr;
    address_generator dut(clk,rst,start,advance,base,row_stride,col_stride,rows,cols,valid,done,addr);
    always #5 clk=~clk;
    reg ev,ed; reg [15:0] ea,mb,mrs,mcs; integer nr,nc,pos,i;
    task step;
        input reset,st,adv; input [15:0] b,rs,cs; input [3:0] n,m;
        begin
            @(negedge clk); rst=reset; start=st; advance=adv; base=b; row_stride=rs; col_stride=cs; rows=n; cols=m;
            ed=0;
            if(reset) begin ev=0; ea=0; pos=0; nr=0; nc=0; mb=0; mrs=0; mcs=0; end
            else if(!ev && st) begin mb=b; mrs=rs; mcs=cs; nr=n; nc=m; pos=0; ea=b; ev=n!=0 && m!=0; ed=!ev; end
            else if(ev && adv) begin
                pos=pos+1;
                if(pos==nr*nc) begin ev=0; ed=1; end
                else ea=mb+(pos/nc)*mrs+(pos%nc)*mcs;
            end
            @(posedge clk); #1;
            if(valid!==ev || done!==ed || addr!==ea) $fatal(1,"address mismatch");
        end
    endtask
    initial begin
        step(1,0,0,0,0,0,0,0); step(0,1,0,16'hfffc,16'd17,16'd3,2,3);
        for(i=0;i<8;i=i+1) step(0,i==1,i!=2,0,0,0,1,1);
        step(0,1,0,42,2,3,0,4);
        for(i=0;i<2000;i=i+1) step(i%257==0,i%7==0,i%4!=0,i*199,i*17,i*31,i%16,(i/7)%16);
        $display("RTLRECIPE_ADDRESS_GENERATOR_PASS"); $finish;
    end
endmodule
