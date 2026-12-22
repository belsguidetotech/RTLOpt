module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [7:0] c;
    wire [7:0] p;

    assign p = a ^ b;

    // Bit 0 carry (carry-in is cin)
    assign c[0] = (a[0] & b[0]) | (cin & (a[0] | b[0]));

    genvar i;
    generate
        for (i = 1; i < 8; i = i + 1) begin : gen_carry
            assign c[i] = (a[i] & b[i]) | (c[i-1] & (a[i] | b[i]));
        end
    endgenerate

    assign sum[0] = p[0] ^ cin;
    generate
        for (i = 1; i < 8; i = i + 1) begin : gen_sum
            assign sum[i] = p[i] ^ c[i-1];
        end
    endgenerate

    assign cout = c[7];

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
