`timescale 1ns/1ns

module verified_accu(
    input               clk         ,
    input               rst_n       ,
    input       [7:0]   data_in     ,
    input               valid_in    ,

    output  reg         valid_out   ,
    output  reg [9:0]   data_out
);

    reg [1:0] j;
    wire add_cnt;
    wire first;
    wire last;

    assign add_cnt = ~valid_out | valid_in;
    assign first   = (j == 2'b00);
    assign last    = (j == 2'b10);

    // Johnson counter: 00 -> 01 -> 11 -> 10 -> 00
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            j <= 2'b00;
        end
        else if (add_cnt) begin
            j <= {j[0], ~j[1]};
        end
    end

    // data_out accumulation
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            data_out <= 10'd0;
        end
        else if (add_cnt) begin
            if (first) begin
                data_out <= {2'b00, data_in};
            end
            else begin
                data_out <= data_out + {2'b00, data_in};
            end
        end
    end

    // valid_out
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            valid_out <= 1'b0;
        end
        else begin
            valid_out <= add_cnt & last;
        end
    end

endmodule
