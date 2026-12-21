module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    // Shared per-bit propagate (XOR form)
    wire [7:0] p;

    // Single ripple carry chain: cy[0] = cin, cy[8] = carry out of bit 7
    wire [8:0] cy;

    assign p = a ^ b;

    assign cy[0] = cin;

    // Mux-carry stages: propagate carry-in when p[i]=1, else carry = a[i]
    assign cy[1] = p[0] ? cy[0] : a[0];
    assign cy[2] = p[1] ? cy[1] : a[1];
    assign cy[3] = p[2] ? cy[2] : a[2];
    assign cy[4] = p[3] ? cy[3] : a[3];
    assign cy[5] = p[4] ? cy[4] : a[4];
    assign cy[6] = p[5] ? cy[5] : a[5];
    assign cy[7] = p[6] ? cy[6] : a[6];
    assign cy[8] = p[7] ? cy[7] : a[7];

    // Sum bits use the carry into each bit
    assign sum[0] = p[0] ^ cy[0];
    assign sum[1] = p[1] ^ cy[1];
    assign sum[2] = p[2] ^ cy[2];
    assign sum[3] = p[3] ^ cy[3];
    assign sum[4] = p[4] ^ cy[4];
    assign sum[5] = p[5] ^ cy[5];
    assign sum[6] = p[6] ^ cy[6];
    assign sum[7] = p[7] ^ cy[7];

    assign cout = cy[8];

endmodule
