module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [4:0] low;
    wire [4:0] hi0;
    wire [4:0] hi1;
    wire c4;

    assign low  = {1'b0, a[3:0]} + {1'b0, b[3:0]} + cin;
    assign c4   = low[4];
    assign hi0  = {1'b0, a[7:4]} + {1'b0, b[7:4]};
    assign hi1  = {1'b0, a[7:4]} + {1'b0, b[7:4]} + 1'b1;

    assign sum  = {(c4 ? hi1[3:0] : hi0[3:0]), low[3:0]};
    assign cout = c4 ? hi1[4] : hi0[4];

endmodule
