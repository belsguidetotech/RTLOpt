module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [7:0] pp;
    wire [7:0] gg;
    wire [7:0] cy;

    assign pp = a ^ b;
    assign gg = a & b;

    // Group 0 lookahead (bits 0..3), cy[i] = carry out of bit i
    assign cy[0] = gg[0] | (pp[0] & cin);
    assign cy[1] = gg[1]
                 | (pp[1] & gg[0])
                 | (pp[1] & pp[0] & cin);
    assign cy[2] = gg[2]
                 | (pp[2] & gg[1])
                 | (pp[2] & pp[1] & gg[0])
                 | (pp[2] & pp[1] & pp[0] & cin);
    assign cy[3] = gg[3]
                 | (pp[3] & gg[2])
                 | (pp[3] & pp[2] & gg[1])
                 | (pp[3] & pp[2] & pp[1] & gg[0])
                 | (pp[3] & pp[2] & pp[1] & pp[0] & cin);

    // Group 1 lookahead (bits 4..7), group carry-in is cy[3]
    assign cy[4] = gg[4] | (pp[4] & cy[3]);
    assign cy[5] = gg[5]
                 | (pp[5] & gg[4])
                 | (pp[5] & pp[4] & cy[3]);
    assign cy[6] = gg[6]
                 | (pp[6] & gg[5])
                 | (pp[6] & pp[5] & gg[4])
                 | (pp[6] & pp[5] & pp[4] & cy[3]);
    assign cy[7] = gg[7]
                 | (pp[7] & gg[6])
                 | (pp[7] & pp[6] & gg[5])
                 | (pp[7] & pp[6] & pp[5] & gg[4])
                 | (pp[7] & pp[6] & pp[5] & pp[4] & cy[3]);

    assign sum[0] = pp[0] ^ cin;
    assign sum[1] = pp[1] ^ cy[0];
    assign sum[2] = pp[2] ^ cy[1];
    assign sum[3] = pp[3] ^ cy[2];
    assign sum[4] = pp[4] ^ cy[3];
    assign sum[5] = pp[5] ^ cy[4];
    assign sum[6] = pp[6] ^ cy[5];
    assign sum[7] = pp[7] ^ cy[6];

    assign cout = cy[7];

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
