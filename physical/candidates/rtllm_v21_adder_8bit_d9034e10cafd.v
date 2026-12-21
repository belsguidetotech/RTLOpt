module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [7:0] p, g;
    wire c1, c2, c3, c4, c5, c6, c7, c8;
    wire G30, P30;

    assign p = a ^ b;
    assign g = a & b;

    // Block 0 carries (flattened, from cin)
    assign c1 = g[0] | (p[0] & cin);
    assign c2 = g[1] | (p[1] & g[0]) | (p[1] & p[0] & cin);
    assign c3 = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0])
              | (p[2] & p[1] & p[0] & cin);

    assign G30 = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1])
               | (p[3] & p[2] & p[1] & g[0]);
    assign P30 = p[3] & p[2] & p[1] & p[0];
    assign c4 = G30 | (P30 & cin);

    // Block 1 carries (flattened, from c4)
    assign c5 = g[4] | (p[4] & c4);
    assign c6 = g[5] | (p[5] & g[4]) | (p[5] & p[4] & c4);
    assign c7 = g[6] | (p[6] & g[5]) | (p[6] & p[5] & g[4])
              | (p[6] & p[5] & p[4] & c4);

    wire G74, P74;
    assign G74 = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5])
               | (p[7] & p[6] & p[5] & g[4]);
    assign P74 = p[7] & p[6] & p[5] & p[4];
    assign c8 = G74 | (P74 & c4);

    assign sum[0] = p[0] ^ cin;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;
    assign sum[4] = p[4] ^ c4;
    assign sum[5] = p[5] ^ c5;
    assign sum[6] = p[6] ^ c6;
    assign sum[7] = p[7] ^ c7;

    assign cout = c8;

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
