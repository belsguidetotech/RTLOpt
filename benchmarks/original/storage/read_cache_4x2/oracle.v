`timescale 1ns/1ps
module read_cache_4x2_tb;
    reg clk=0,rst=1,req_valid=0,rsp_ready=0;
    reg [7:0] req_addr=0;
    wire req_ready,rsp_valid;
    wire [15:0] rsp_data;
    wire mem_req_valid,mem_rsp_ready;
    wire [6:0] mem_req_addr;
    reg mem_req_ready=0,mem_rsp_valid=0;
    reg [31:0] mem_rsp_data=0;
    read_cache_4x2 dut(clk,rst,req_valid,req_addr,req_ready,rsp_valid,rsp_data,
        rsp_ready,mem_req_valid,mem_req_addr,mem_req_ready,mem_rsp_valid,
        mem_rsp_data,mem_rsp_ready);
    always #5 clk=~clk;
    // Independent reference tracks only resident line addresses and the backing store.
    integer resident [0:3];
    integer i, seed=23018, hits=0, misses=0, reads=0, evictions=0;
    integer memory_requests=0;
    function [15:0] memory_word;
        input [7:0] address;
        begin memory_word=16'h53c9 ^ (address*16'd173); end
    endfunction
    always @(posedge clk)
        if (!rst && mem_req_valid && mem_req_ready)
            memory_requests=memory_requests+1;
    task check_ports;
        input cr, rv, mr, lr;
        input [6:0] line;
        input [15:0] word_value;
        begin
            #1;
            if ({req_ready,rsp_valid,mem_req_valid,mem_rsp_ready} !== {cr,rv,mr,lr})
                $fatal(1,"Cache handshake mismatch");
            if (mem_req_addr !== line || rsp_data !== word_value)
                $fatal(1,"Cache output mismatch");
        end
    endtask
    task read_word;
        input [7:0] address;
        input integer request_stalls, memory_wait, response_stalls;
        integer line_number, slot, k, prior_count;
        reg hit;
        reg [15:0] expected;
        begin
            line_number=address/2; slot=line_number%4;
            hit=(resident[slot]==line_number);
            expected=memory_word(address);
            prior_count=memory_requests;
            @(negedge clk);
            req_valid=1; req_addr=address; rsp_ready=0;
            mem_req_ready=0; mem_rsp_valid=0;
            check_ports(1,0,0,0,0,0);
            @(posedge clk);
            @(negedge clk); req_valid=0;
            if (hit) begin
                hits=hits+1;
                check_ports(0,1,0,0,0,expected);
            end else begin
                misses=misses+1;
                if (resident[slot]!=-1) evictions=evictions+1;
                for(k=0;k<request_stalls;k=k+1) begin
                    check_ports(0,0,1,0,line_number,0);
                    @(posedge clk); @(negedge clk);
                end
                mem_req_ready=1;
                check_ports(0,0,1,0,line_number,0);
                @(posedge clk); @(negedge clk); mem_req_ready=0;
                for(k=0;k<memory_wait;k=k+1) begin
                    check_ports(0,0,0,1,0,0);
                    @(posedge clk); @(negedge clk);
                end
                mem_rsp_data={memory_word(2*line_number+1),memory_word(2*line_number)};
                mem_rsp_valid=1;
                check_ports(0,0,0,1,0,0);
                @(posedge clk); @(negedge clk); mem_rsp_valid=0;
                resident[slot]=line_number;
            end
            for(k=0;k<response_stalls;k=k+1) begin
                check_ports(0,1,0,0,0,expected);
                @(posedge clk); @(negedge clk);
            end
            rsp_ready=1;
            check_ports(0,1,0,0,0,expected);
            @(posedge clk); @(negedge clk); rsp_ready=0;
            check_ports(1,0,0,0,0,0);
            if(memory_requests-prior_count !== (hit ? 0 : 1))
                $fatal(1,"Incorrect number of memory transactions");
            reads=reads+1;
        end
    endtask
    initial begin
        for(i=0;i<4;i=i+1) resident[i]=-1;
        @(posedge clk); @(negedge clk); rst=0;
        read_word(0,2,3,2); read_word(1,0,0,1);
        read_word(2,1,2,0); read_word(4,0,1,2); read_word(6,2,0,1);
        read_word(8,1,3,2); read_word(0,0,1,0);
        for(i=0;i<256;i=i+1)
            read_word($random(seed),$unsigned($random(seed))%3,
                $unsigned($random(seed))%4,$unsigned($random(seed))%3);
        // Reset invalidates an otherwise resident line.
        read_word(42,1,1,1);
        @(negedge clk); rst=1;
        @(posedge clk); @(negedge clk); rst=0;
        for(i=0;i<4;i=i+1) resident[i]=-1;
        read_word(42,2,2,2); read_word(43,0,0,0);
        if (reads!=hits+misses || memory_requests!=misses ||
            hits==0 || misses==0 || evictions==0)
            $fatal(1,"Cache coverage/accounting failure");
        $display("reads=%0d hits=%0d misses=%0d evictions=%0d",reads,hits,misses,evictions);
        $display("RTLRECIPE_READ_CACHE_4X2_PASS");
        $finish;
    end
    initial begin #1000000; $fatal(1,"Timeout"); end
endmodule
