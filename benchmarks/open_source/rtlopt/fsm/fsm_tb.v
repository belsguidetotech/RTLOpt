`timescale 1ns/1ps
// RTLRecipe independent directed+deterministic testbench for RTL-OPT FSM.
// The temporal oracle below is deliberately not a comparison against expert RTL.
module rtlopt_fsm_tb;
    reg clk = 1'b0;
    reg rst_n = 1'b0;
    reg start = 1'b0;
    reg [7:0] data_in = 8'h00;
    wire [7:0] data_out;
    wire done;
    integer state = 0;
    integer step_count = 0;
    reg [31:0] rng = 32'h8f23bc5a;
    reg [7:0] expected_data;
    reg expected_done;

    fsm dut (
        .clk(clk), .rst_n(rst_n), .start(start),
        .data_in(data_in), .data_out(data_out), .done(done)
    );
    always #5 clk = ~clk;

    // States: idle=0, start=1, read=2, proc1=3, proc2=4,
    // proc3=5, wait=6, done=7, error=8.
    task automatic advance(input reg input_start, input reg [7:0] input_data);
        begin
            @(negedge clk);
            start = input_start;
            data_in = input_data;
            // Predict state reached at the upcoming rising edge.
            case (state)
              0: state = input_start ? 1 : 0;
              1: state = input_data[0] ? 2 : 8;
              2: state = (input_data[3:1] == 3'b101) ? 3 : 6;
              3: state = 4;
              4: state = input_data[7] ? 5 : 6;
              5: state = 7;
              6: state = input_data[4] ? 2 : 6;
              7: state = 0;
              8: state = (input_data[2:0] == 3'b111) ? 0 : 8;
              default: $fatal(1, "Invalid oracle state");
            endcase
            @(posedge clk);
            #1;
            expected_data = 8'h00;
            expected_done = 1'b0;
            case (state)
              2: expected_data = input_data;
              3: expected_data = input_data + 8'h01;
              4: expected_data = input_data << 1;
              5: expected_data = input_data ^ 8'hff;
              7: begin expected_data = input_data; expected_done = 1'b1; end
              8: expected_data = 8'hee;
            endcase
            if ({data_out, done} !== {expected_data, expected_done}) begin
                $display("FSM_MISMATCH step=%0d state=%0d input=%h got=%h/%b want=%h/%b",
                    step_count, state, input_data, data_out, done, expected_data, expected_done);
                $fatal(1, "FSM behavior mismatch");
            end
            step_count = step_count + 1;
        end
    endtask

    integer i;
    initial begin
        @(posedge clk); #1;
        if (done !== 1'b0) $fatal(1, "Reset state output mismatch");
        @(negedge clk); rst_n = 1'b1;
        // Directed path: idle -> start -> read -> proc1 -> proc2 -> proc3 -> done -> idle
        advance(1'b1, 8'h01);
        advance(1'b0, 8'h01);
        advance(1'b0, 8'h0a);
        advance(1'b0, 8'h20);
        advance(1'b0, 8'h80);
        advance(1'b0, 8'h55);
        advance(1'b0, 8'h16);
        advance(1'b0, 8'h10);
        // Another path: start -> error -> error -> idle.
        advance(1'b1, 8'h00);
        advance(1'b0, 8'h00);
        advance(1'b0, 8'h00);
        advance(1'b0, 8'h07);
        advance(1'b0, 8'h00);
        for (i=0; i<128; i=i+1) begin
            rng = {rng[30:0], rng[31] ^ rng[21] ^ rng[1] ^ rng[0]};
            advance(rng[3], rng[15:8]);
        end
        $display("RTLRECIPE_FSM_PASS steps=%0d", step_count);
        $finish;
    end
    initial begin #5000; $fatal(1, "FSM simulation timeout"); end
endmodule
