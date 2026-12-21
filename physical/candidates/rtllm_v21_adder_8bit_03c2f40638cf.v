module verified_adder_8bit(
    input [7:0] a,
    input [7:0] b,
    input cin,
    output [7:0] sum,
    output cout
);

    wire [3:0] low_sum;
    wire [3:0] hi0;
    wire [3:0] hi1;
    wire c4;
    wire co0;
    wire co1;

    assign {c4, low_sum} = {1'b0, a[3:0]} + {1'b0, b[3:0]} + {4'b0000, cin};

    assign {co0, hi0} = {1'b0, a[7:4]} + {1'b0, b[7:4]} + 5'd0;
    assign {co1, hi1} = {1'b0, a[7:4]} + {1'b0, b[7:4]} + 5'd1;

    assign sum[3:0] = low_sum;
    assign sum[7:4] = c4 ? hi1 : hi0;
    assign cout = c4 ? co1 : co0;

endmodule
