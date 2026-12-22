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

    // Reload select terms (ordered priority resolved)
    wire selA = pass_request & green & gt10;
    wire selB = ~green & p_green;
    wire selC = ~yellow & p_yellow;
    wire selD = ~red & p_red;

    wire sel10  = selA | (~selB & ~selC & selD);
    wire sel60  = ~selA & selB;
    wire sel5   = ~selA & ~selB & selC;
    wire dec_en = ~(selA | selB | selC | selD);

    // Explicit borrow-chain decrement
    wire [7:0] zlow;
    assign zlow[0] = 1'b1;
    assign zlow[1] = ~cnt[0];
    assign zlow[2] = zlow[1] & ~cnt[1];
    assign zlow[3] = zlow[2] & ~cnt[2];
    assign zlow[4] = zlow[3] & ~cnt[3];
    assign zlow[5] = zlow[4] & ~cnt[4];
    assign zlow[6] = zlow[5] & ~cnt[5];
    assign zlow[7] = zlow[6] & ~cnt[6];

    wire [7:0] d = cnt ^ zlow;

    wire [7:0] n;
    assign n[0] = sel5 | (dec_en & d[0]);
    assign n[1] = sel10 | (dec_en & d[1]);
    assign n[2] = sel60 | sel5 | (dec_en & d[2]);
    assign n[3] = sel10 | sel60 | (dec_en & d[3]);
    assign n[4] = sel60 | (dec_en & d[4]);
    assign n[5] = sel60 | (dec_en & d[5]);
    assign n[6] = dec_en & d[6];
    assign n[7] = dec_en & d[7];

    always @(posedge clk or negedge rst_n)
        if (!rst_n)
            cnt <= 8'd10;
        else
            cnt <= n;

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
