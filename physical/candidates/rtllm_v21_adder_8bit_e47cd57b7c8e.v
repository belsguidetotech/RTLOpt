module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    // Per-bit propagate (XOR form), shared by sum XOR and carry mux select
    wire [7:0] pp;

    // Carry INTO each bit position; cy[8] is the carry-out
    wire [8:0] cy;

    assign pp = a ^ b;

    // Propagate-selected multiplexer carry chain:
    //   pp[i] = 1 : carry-out equals carry-in
    //   pp[i] = 0 : a[i] == b[i], so carry-out equals a[i]
    assign cy[0] = cin;
    assign cy[1] = pp[0] ? cy[0] : a[0];
    assign cy[2] = pp[1] ? cy[1] : a[1];
    assign cy[3] = pp[2] ? cy[2] : a[2];
    assign cy[4] = pp[3] ? cy[3] : a[3];
    assign cy[5] = pp[4] ? cy[4] : a[4];
    assign cy[6] = pp[5] ? cy[5] : a[5];
    assign cy[7] = pp[6] ? cy[6] : a[6];
    assign cy[8] = pp[7] ? cy[7] : a[7];

    // Sum bits: propagate XOR carry-in of the same bit
    assign sum[0] = pp[0] ^ cy[0];
    assign sum[1] = pp[1] ^ cy[1];
    assign sum[2] = pp[2] ^ cy[2];
    assign sum[3] = pp[3] ^ cy[3];
    assign sum[4] = pp[4] ^ cy[4];
    assign sum[5] = pp[5] ^ cy[5];
    assign sum[6] = pp[6] ^ cy[6];
    assign sum[7] = pp[7] ^ cy[7];

    // Carry-out
    assign cout = cy[8];

endmodule
