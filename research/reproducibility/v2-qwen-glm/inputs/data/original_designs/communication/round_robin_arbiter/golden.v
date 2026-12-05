`timescale 1ns/1ps
module round_robin_arbiter (
    input wire clk,
    input wire rst,
    input wire [3:0] req,
    output reg [3:0] grant
);
    reg [1:0] next_priority;
    reg [3:0] choice;
    always @* begin
        choice = 4'b0000;
        case (next_priority)
            2'd0: begin
                if (req[0]) choice = 4'b0001;
                else if (req[1]) choice = 4'b0010;
                else if (req[2]) choice = 4'b0100;
                else if (req[3]) choice = 4'b1000;
            end
            2'd1: begin
                if (req[1]) choice = 4'b0010;
                else if (req[2]) choice = 4'b0100;
                else if (req[3]) choice = 4'b1000;
                else if (req[0]) choice = 4'b0001;
            end
            2'd2: begin
                if (req[2]) choice = 4'b0100;
                else if (req[3]) choice = 4'b1000;
                else if (req[0]) choice = 4'b0001;
                else if (req[1]) choice = 4'b0010;
            end
            2'd3: begin
                if (req[3]) choice = 4'b1000;
                else if (req[0]) choice = 4'b0001;
                else if (req[1]) choice = 4'b0010;
                else if (req[2]) choice = 4'b0100;
            end
            default: choice = 4'b0000;
        endcase
    end
    always @(posedge clk) begin
        if (rst) begin
            grant <= 4'b0000;
            next_priority <= 2'd0;
        end else begin
            grant <= choice;
            case (choice)
                4'b0001: next_priority <= 2'd1;
                4'b0010: next_priority <= 2'd2;
                4'b0100: next_priority <= 2'd3;
                4'b1000: next_priority <= 2'd0;
                default: next_priority <= next_priority;
            endcase
        end
    end
endmodule
