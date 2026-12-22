`timescale 1ns/1ns

module verified_traffic_light
    (
        input rst_n,
        input clk,
        input pass_request,
        output wire [7:0] clock,
        output reg red,
        output reg yellow,
        output reg green
    );

    parameter   idle = 2'd0,
                s1_red = 2'd1,
                s2_yellow = 2'd2,
                s3_green = 2'd3;

    reg [7:0] cnt;
    reg [1:0] state;
    reg p_red, p_yellow, p_green;

    // Shared comparator terms
    wire hi_nz = |cnt[7:4];
    wire eq3   = ~hi_nz & (cnt[3:0] == 4'd3);
    wire gt10  = hi_nz | (cnt[3] & (cnt[2] | (cnt[1] & cnt[0])));

    // Successor of the current state when the count reaches 3
    reg [1:0] succ;
    always @(*)
    begin
        case (state)
            s1_red:    succ = s3_green;
            s3_green:  succ = s2_yellow;
            s2_yellow: succ = s1_red;
            default:   succ = s1_red;
        endcase
    end

    wire is_idle = (state == idle);
    wire [1:0] state_next = is_idle ? s1_red : (eq3 ? succ : state);

    always @(posedge clk or negedge rst_n)
    begin
        if (!rst_n)
        begin
            state <= idle;
            p_red <= 1'b0;
            p_green <= 1'b0;
            p_yellow <= 1'b0;
        end
        else
        begin
            state <= state_next;
            p_red <= (state == s1_red);
            p_yellow <= (state == s2_yellow);
            p_green <= (state == s3_green);
        end
    end

    always @(posedge clk or negedge rst_n)
        if (!rst_n)
            cnt <= 8'd10;
        else if (pass_request && green && gt10)
            cnt <= 8'd10;
        else if (!green && p_green)
            cnt <= 8'd60;
        else if (!yellow && p_yellow)
            cnt <= 8'd5;
        else if (!red && p_red)
            cnt <= 8'd10;
        else
            cnt <= cnt - 8'd1;

    assign clock = cnt;

    always @(posedge clk or negedge rst_n)
        if (!rst_n)
        begin
            yellow <= 1'b0;
            red <= 1'b0;
            green <= 1'b0;
        end
        else
        begin
            yellow <= p_yellow;
            red <= p_red;
            green <= p_green;
        end

endmodule
