module verified_adder_8bit(
    input  [7:0] a, b,
    input        cin,
    output [7:0] sum,
    output       cout
);

    wire [3:0] lo;
    wire [3:0] mid0, mid1;
    wire [2:0] hi;
    wire [2:0] s0, s1;
    wire [1:0] mid_carry;

    assign lo[0]   = cin;
    assign mid0[0] = 1'b0;
    assign mid1[0] = 1'b1;

    genvar i;
    generate
        for (i = 0; i < 3; i = i + 1) begin : lower_middle
            wire [1:0] candidates;

            full_adder fa_l (
                .a    (a[i]),
                .b    (b[i]),
                .cin  (lo[i]),
                .sum  (sum[i]),
                .cout (lo[i+1])
            );

            full_adder fa_m0 (
                .a    (a[i+3]),
                .b    (b[i+3]),
                .cin  (mid0[i]),
                .sum  (s0[i]),
                .cout (mid0[i+1])
            );

            full_adder fa_m1 (
                .a    (a[i+3]),
                .b    (b[i+3]),
                .cin  (mid1[i]),
                .sum  (s1[i]),
                .cout (mid1[i+1])
            );

            assign candidates = {s1[i], s0[i]};
            assign sum[i+3] = candidates[lo[3]];
        end

        for (i = 0; i < 2; i = i + 1) begin : upper
            full_adder fa_h (
                .a    (a[i+6]),
                .b    (b[i+6]),
                .cin  (hi[i]),
                .sum  (sum[i+6]),
                .cout (hi[i+1])
            );
        end
    endgenerate

    assign mid_carry = {mid1[3], mid0[3]};
    assign hi[0] = mid_carry[lo[3]];
    assign cout = hi[2];

endmodule

module full_adder(
    input  a, b, cin,
    output sum, cout
);

    assign {cout, sum} = a + b + cin;

endmodule
