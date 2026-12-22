module verified_right_shifter(clk, q, d);

    input        clk;
    input        d;
    output [7:0] q;

    wire [7:0] q;
    reg  [7:0] bits;

    initial bits = 8'b0;

    genvar i;
    generate
        for (i = 0; i < 8; i = i + 1) begin : shift_stage
            reg stage_q;
            initial stage_q = 1'b0;
            if (i == 7) begin : msb_stage
                always @(posedge clk) begin
                    stage_q <= d;
                end
            end else begin : mid_stage
                always @(posedge clk) begin
                    stage_q <= shift_stage[i+1].stage_q;
                end
            end
            assign q[i] = stage_q;
        end
    endgenerate

endmodule
