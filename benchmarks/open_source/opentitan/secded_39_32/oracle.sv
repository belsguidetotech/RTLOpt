`timescale 1ns/1ps
`include "prim_secded_39_32_dec.sv"

module secded_39_32_tb;
    reg [31:0] payload;
    wire [38:0] encoded;
    reg [38:0] received;
    wire [31:0] decoded;
    wire [6:0] syndrome;
    wire [1:0] err;
    integer n,i,j,seed,cases;

    prim_secded_39_32_enc dut(
        .data_i(payload),
        .data_o(encoded)
    );

    prim_secded_39_32_dec oracle(
        .data_i(received),
        .data_o(decoded),
        .syndrome_o(syndrome),
        .err_o(err)
    );

    initial begin
        seed=12345;
        cases=0;

        for(n=0;n<128;n=n+1) begin
            if(n==0) payload=0;
            else if(n==1) payload=32'hffffffff;
            else if(n<34) payload=32'b1 << (n-2);
            else payload=$random(seed);

            #1;
            if(encoded[31:0] !== payload)
                $fatal(1,"Systematic encoding failed");

            received=encoded;
            #1;
            if(decoded !== payload || err !== 2'b00 ||
                syndrome !== 7'b0)
                $fatal(1,"Clean codeword failed");
            cases=cases+1;

            for(i=0;i<39;i=i+1) begin
                received=encoded ^ (39'b1 << i);
                #1;
                if(decoded !== payload || err !== 2'b01)
                    $fatal(1,"Single error correction failed");
                cases=cases+1;
            end

            for(i=0;i<39;i=i+1)
                for(j=i+1;j<39;j=j+1) begin
                    received=encoded ^
                        (39'b1 << i) ^ (39'b1 << j);
                    #1;
                    if(err !== 2'b10)
                        $fatal(1,"Double error detection failed");
                    cases=cases+1;
                end
        end

        $display("Cases: %0d",cases);
        $display("RTLRECIPE_OPENTITAN_SECDED_PASS");
        $finish;
    end
endmodule
