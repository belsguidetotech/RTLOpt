module verified_adder_8bit(
    input  [7:0] a,
    input  [7:0] b,
    input        cin,
    output [7:0] sum,
    output       cout
);
    wire        c4;
    wire [3:0]  sum_hi0;
    wire [3:0]  sum_hi1;
    wire        cout_hi0;
    wire        cout_hi1;

    adder4_ripple u_low (
        .a    (a[3:0]),
        .b    (b[3:0]),
        .cin  (cin),
        .sum  (sum[3:0]),
        .cout (c4)
    );

    adder4_ripple u_high_carry0 (
        .a    (a[7:4]),
        .b    (b[7:4]),
        .cin  (1'b0),
        .sum  (sum_hi0),
        .cout (cout_hi0)
    );

    adder4_ripple u_high_carry1 (
        .a    (a[7:4]),
        .b    (b[7:4]),
        .cin  (1'b1),
        .sum  (sum_hi1),
        .cout (cout_hi1)
    );

    assign sum[7:4] = c4 ? sum_hi1 : sum_hi0;
    assign cout     = c4 ? cout_hi1 : cout_hi0;
endmodule

module adder4_ripple(
    input  [3:0] a,
    input  [3:0] b,
    input        cin,
    output [3:0] sum,
    output       cout
);
    wire [3:0] c;

    full_adder FA0 (.a(a[0]), .b(b[0]), .cin(cin),  .sum(sum[0]), .cout(c[0]));
    full_adder FA1 (.a(a[1]), .b(b[1]), .cin(c[0]), .sum(sum[1]), .cout(c[1]));
    full_adder FA2 (.a(a[2]), .b(b[2]), .cin(c[1]), .sum(sum[2]), .cout(c[2]));
    full_adder FA3 (.a(a[3]), .b(b[3]), .cin(c[2]), .sum(sum[3]), .cout(c[3]));

    assign cout = c[3];
endmodule

module full_adder(
    input  a,
    input  b,
    input  cin,
    output sum,
    output cout
);
    assign {cout, sum} = a + b + cin;
endmodule
