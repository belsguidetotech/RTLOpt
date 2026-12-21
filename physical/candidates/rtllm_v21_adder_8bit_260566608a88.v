module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [4:0] low;
    wire [4:0] high0;
    wire [4:0] high1;
    wire sel;

    assign low   = {1'b0, a[3:0]} + {1'b0, b[3:0]} + cin;
    assign high0 = {1'b0, a[7:4]} + {1'b0, b[7:4]} + 1'b0;
    assign high1 = {1'b0, a[7:4]} + {1'b0, b[7:4]} + 1'b1;

    assign sel  = low[4];
    assign sum  = {sel ? high1[3:0] : high0[3:0], low[3:0]};
    assign cout = sel ? high1[4] : high0[4];

endmodule
