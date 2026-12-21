module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [7:0] p;
    wire [7:0] c;
    wire [7:0] cin_i;

    assign p = a ^ b;

    assign cin_i[0] = cin;
    assign cin_i[1] = c[0];
    assign cin_i[2] = c[1];
    assign cin_i[3] = c[2];
    assign cin_i[4] = c[3];
    assign cin_i[5] = c[4];
    assign cin_i[6] = c[5];
    assign cin_i[7] = c[6];

    assign sum = p ^ cin_i;

    assign c[0] = p[0] ? cin_i[0] : a[0];
    assign c[1] = p[1] ? cin_i[1] : a[1];
    assign c[2] = p[2] ? cin_i[2] : a[2];
    assign c[3] = p[3] ? cin_i[3] : a[3];
    assign c[4] = p[4] ? cin_i[4] : a[4];
    assign c[5] = p[5] ? cin_i[5] : a[5];
    assign c[6] = p[6] ? cin_i[6] : a[6];
    assign c[7] = p[7] ? cin_i[7] : a[7];

    assign cout = c[7];

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
