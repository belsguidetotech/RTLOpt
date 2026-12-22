`timescale 1ns/1ns

module verified_accu(
    input               clk         ,
    input               rst_n       ,
    input       [7:0]   data_in     ,
    input               valid_in    ,

    output  reg         valid_out   ,
    output  reg [9:0]   data_out
);

    reg [1:0] count;
    wire add_cnt;
    wire ready_add;
    wire end_cnt;

    assign ready_add = ~valid_out | valid_in;
    assign add_cnt   = ready_add;
    assign end_cnt   = add_cnt & (count == 2'd3);

    // count: 2-bit counter wraps from 3 to 0 naturally
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            count <= 2'd0;
        end
        else if (add_cnt) begin
            count <= count + 1'b1;
        end
    end

    // data_out accumulation
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            data_out <= 10'd0;
        end
        else if (add_cnt) begin
            if (count == 2'd0) begin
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
            valid_out <= end_cnt;
        end
    end

endmodule
