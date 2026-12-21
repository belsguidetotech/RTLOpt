module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [7:0] p;
    wire [8:0] c;

    assign p = a ^ b;

    // c[i] is the carry out of bit i (golden convention)
    assign c[0] = p[0] ? cin : a[0];
    assign c[1] = p[1] ? c[0] : a[1];
    assign c[2] = p[2] ? c[1] : a[2];
    assign c[3] = p[3] ? c[2] : a[3];
    assign c[4] = p[4] ? c[3] : a[4];
    assign c[5] = p[5] ? c[4] : a[5];
    assign c[6] = p[6] ? c[5] : a[6];
    assign c[7] = p[7] ? c[6] : a[7];

    assign sum[0] = p[0] ^ cin;
    assign sum[1] = p[1] ^ c[0];
    assign sum[2] = p[2] ^ c[1];
    assign sum[3] = p[3] ^ c[2];
    assign sum[4] = p[4] ^ c[3];
    assign sum[5] = p[5] ^ c[4];
    assign sum[6] = p[6] ^ c[5];
    assign sum[7] = p[7] ^ c[6];

    assign cout = c[7];

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
