module verified_adder_8bit(
    input [7:0] a,
    input [7:0] b,
    input cin,
    output [7:0] sum,
    output cout
);

    wire [3:0] low_sum;
    wire c4;
    wire [3:0] hi0;
    wire co0;
    wire [3:0] inc;
    wire inc_cout;

    assign {c4, low_sum} = {1'b0, a[3:0]} + {1'b0, b[3:0]} + {4'b0000, cin};

    assign {co0, hi0} = {1'b0, a[7:4]} + {1'b0, b[7:4]} + 5'd0;

    assign inc[0] = hi0[0] ^ c4;
    assign inc[1] = hi0[1] ^ (c4 & hi0[0]);
    assign inc[2] = hi0[2] ^ (c4 & hi0[0] & hi0[1]);
    assign inc[3] = hi0[3] ^ (c4 & hi0[0] & hi0[1] & hi0[2]);
    assign inc_cout = c4 & hi0[0] & hi0[1] & hi0[2] & hi0[3];

    assign sum[3:0] = low_sum;
    assign sum[7:4] = inc;
    assign cout = co0 | inc_cout;

endmodule
