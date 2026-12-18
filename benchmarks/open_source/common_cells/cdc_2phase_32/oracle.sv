`timescale 1ns/1ps

module cdc_tb #(
    parameter integer SRC_HALF = 3,
    parameter integer DST_HALF = 7
);
    localparam integer N = 256;

    logic src_clk_i = 0;
    logic dst_clk_i = 0;
    logic src_rst_ni = 1;
    logic dst_rst_ni = 1;

    logic [31:0] src_data_i = 0;
    logic src_valid_i = 0;
    wire src_ready_o;

    wire [31:0] dst_data_o;
    wire dst_valid_o;
    logic dst_ready_i = 0;

    integer sent = 0;
    integer received = 0;
    integer dst_cycles = 0;
    logic stalled = 0;
    logic [31:0] held_data;

    cc_cdc_2phase_synth dut (.*);

    always #(SRC_HALF) src_clk_i = ~src_clk_i;

    initial begin
        #1;
        forever #(DST_HALF)
            dst_clk_i = ~dst_clk_i;
    end

    function automatic logic [31:0] payload(
        input integer index
    );
        payload = 32'h9e3779b9 * (index + 1)
                  ^ 32'ha5a55a5a;
    endfunction

    initial begin
        #1;
        src_rst_ni = 0;
        dst_rst_ni = 0;
        #50;

        fork
            begin
                @(posedge src_clk_i);
                #1 src_rst_ni = 1;
            end
            begin
                @(posedge dst_clk_i);
                #1 dst_rst_ni = 1;
            end
        join
    end

    always @(negedge src_clk_i) begin
        if (!src_rst_ni || !dst_rst_ni) begin
            src_valid_i = 0;
        end else if (sent < N) begin
            src_valid_i = 1;
            src_data_i = payload(sent);
        end else begin
            src_valid_i = 0;
        end
    end

    always @(posedge src_clk_i) begin
        if (src_rst_ni && src_valid_i && src_ready_o)
            sent = sent + 1;
    end

    always @(negedge dst_clk_i) begin
        if (!dst_rst_ni)
            dst_ready_i = 0;
        else begin
            dst_cycles = dst_cycles + 1;
            dst_ready_i = (dst_cycles % 11 < 6);
        end
    end

    always @(posedge dst_clk_i) begin
        if (dst_rst_ni) begin

            if (stalled) begin
                if (!dst_valid_o ||
                    dst_data_o !== held_data)
                    $fatal(1,"Backpressure stability failed");
            end

            stalled = dst_valid_o && !dst_ready_i;
            held_data = dst_data_o;

            if (dst_valid_o && dst_ready_i) begin

                if (received >= sent || received >= N)
                    $fatal(1,"Unexpected transaction");

                if (dst_data_o !== payload(received))
                    $fatal(1,"Payload mismatch");

                received = received + 1;
            end
        end
    end

    initial begin
        wait(received == N);

        repeat(20) @(negedge dst_clk_i);

        if(sent != N || received != N)
            $fatal(1,"Transaction count mismatch");

        $display("Transfers: sent=%0d received=%0d",
                 sent, received);

        $display("RTLRECIPE_PULP_CDC_PASS");
        $finish;
    end

    initial begin
        #200000;
        $fatal(1,"CDC timeout");
    end
endmodule
