module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry signals for lower CLA (bits 0-3)
    wire [3:0] c_lower;

    // Instantiate lower 4-bit CLA (bits [3:0])
    cla_4bit cla_lower (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum[3:0]),
        .cout(c_lower[3])
    );

    // Instantiate upper 4-bit RCA (bits [7:4])
    wire c4, c5, c6;
    full_adder FA4 (.a(a[4]), .b(b[4]), .cin(c_lower[3]), .sum(sum[4]), .cout(c4));
    full_adder FA5 (.a(a[5]), .b(b[5]), .cin(c4), .sum(sum[5]), .cout(c5));
    full_adder FA6 (.a(a[6]), .b(b[6]), .cin(c5), .sum(sum[6]), .cout(c6));
    full_adder FA7 (.a(a[7]), .b(b[7]), .cin(c6), .sum(sum[7]), .cout(cout));

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule

module cla_4bit(
    input [3:0] a, b,
    input cin,
    output [3:0] sum,
    output cout);

    // Compute propagate and generate for each bit
    wire [3:0] pg, gg;
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_bits
            assign pg[i] = a[i] ^ b[i];
            assign gg[i] = a[i] & b[i];
        end
    endgenerate

    // Compute carries using CLA logic
    wire c0, c1, c2, c3;
    assign c0 = cin;
    assign c1 = gg[0] | (pg[0] & c0);
    assign c2 = gg[1] | (pg[1] & gg[0]) | (pg[1] & pg[0] & c0);
    assign c3 = gg[2] | (pg[2] & gg[1]) | (pg[2] & pg[1] & gg[0]) | (pg[2] & pg[1] & pg[0] & c0);

    // Compute sums
    assign sum[0] = pg[0] ^ c0;
    assign sum[1] = pg[1] ^ c1;
    assign sum[2] = pg[2] ^ c2;
    assign sum[3] = pg[3] ^ c3;

    // Final carry out
    assign cout = gg[3] | (pg[3] & gg[2]) | (pg[3] & pg[2] & gg[1]) | (pg[3] & pg[2] & pg[1] & gg[0]) | (pg[3] & pg[2] & pg[1] & pg[0] & c0);

endmodule
