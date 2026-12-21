module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire c4;
    wire cout0, cout1;
    wire [3:0] sum_hi0, sum_hi1;

    assign {c4, sum[3:0]} = a[3:0] + b[3:0] + cin;
    assign {cout0, sum_hi0} = a[7:4] + b[7:4] + 1'b0;
    assign {cout1, sum_hi1} = a[7:4] + b[7:4] + 1'b1;

    assign sum[7:4] = c4 ? sum_hi1 : sum_hi0;
    assign cout = c4 ? cout1 : cout0;

endmodule
