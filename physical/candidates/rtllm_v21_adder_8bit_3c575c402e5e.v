module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry signals: c[0] is cin, c[1] is carry from bit 0, ..., c[7] is cout
    wire [7:0] c;

    // 2-bit CLA for bits [1:0]
    wire p0, g0, p1, g1;
    wire c1, c2;

    // Propagate and generate for bit 0
    assign p0 = a[0] ^ b[0];
    assign g0 = a[0] & b[0];

    // Propagate and generate for bit 1
    assign p1 = a[1] ^ b[1];
    assign g1 = a[1] & b[1];

    // Carry logic for 2-bit CLA
    assign c1 = g0 | (p0 & cin);
    assign c2 = g1 | (p1 & g0) | (p1 & p0 & cin);

    // Sum outputs for bits [1:0]
    assign sum[0] = p0 ^ cin;
    assign sum[1] = p1 ^ c1;

    // Ripple-carry chain for bits [2:7]
    wire c3, c4, c5, c6, c7;

    full_adder FA2 (.a(a[2]), .b(b[2]), .cin(c2), .sum(sum[2]), .cout(c3));
    full_adder FA3 (.a(a[3]), .b(b[3]), .cin(c3), .sum(sum[3]), .cout(c4));
    full_adder FA4 (.a(a[4]), .b(b[4]), .cin(c4), .sum(sum[4]), .cout(c5));
    full_adder FA5 (.a(a[5]), .b(b[5]), .cin(c5), .sum(sum[5]), .cout(c6));
    full_adder FA6 (.a(a[6]), .b(b[6]), .cin(c6), .sum(sum[6]), .cout(c7));
    full_adder FA7 (.a(a[7]), .b(b[7]), .cin(c7), .sum(sum[7]), .cout(cout));

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
