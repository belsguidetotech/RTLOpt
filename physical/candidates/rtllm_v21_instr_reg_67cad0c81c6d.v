module instr_reg (
    input clk,
    input rst,
    input [1:0] fetch,
    input [7:0] data,
    output [2:0] ins,
    output [4:0] ad1,
    output [7:0] ad2
);

    reg [7:0] ins_p1, ins_p2;
    wire en1 = fetch[0] & ~fetch[1];
    wire en2 = fetch[1] & ~fetch[0];
    wire [7:0] nxt1 = en1 ? data : ins_p1;
    wire [7:0] nxt2 = en2 ? data : ins_p2;

    always @(posedge clk or negedge rst) begin
        if (!rst) begin
            ins_p1 <= 8'd0;
            ins_p2 <= 8'd0;
        end else begin
            ins_p1 <= nxt1;
            ins_p2 <= nxt2;
        end
    end

    assign ins = ins_p1[7:5];
    assign ad1 = ins_p1[4:0];
    assign ad2 = ins_p2;

endmodule
