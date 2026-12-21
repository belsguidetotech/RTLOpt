module verified_adder_8bit(
    input [7:0] a,
    input [7:0] b,
    input cin,
    output [7:0] sum,
    output cout
);
    wire [3:0] lo;
    wire [3:0] hi0;
    wire [3:0] hi1;
    wire c4;
    wire co0;
    wire co1;

    ripple4 u0 (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(lo),
        .cout(c4)
    );

    ripple4 u1 (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(1'b0),
        .sum(hi0),
        .cout(co0)
    );

    ripple4 u2 (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(1'b1),
        .sum(hi1),
        .cout(co1)
    );

    assign sum[3:0] = lo;
    assign sum[7:4] = c4 ? hi1 : hi0;
    assign cout = c4 ? co1 : co0;
endmodule

module ripple4(
    input [3:0] a,
    input [3:0] b,
    input cin,
    output [3:0] sum,
    output cout
);
    wire [4:0] c;
    genvar i;

    assign c[0] = cin;

    generate
        for (i = 0; i < 4; i = i + 1) begin : g
            full_adder f (
                .a(a[i]),
                .b(b[i]),
                .cin(c[i]),
                .sum(sum[i]),
                .cout(c[i+1])
            );
        end
    endgenerate

    assign cout = c[4];
endmodule

module full_adder(
    input a,
    input b,
    input cin,
    output sum,
    output cout
);
    assign {cout, sum} = a + b + cin;
endmodule
