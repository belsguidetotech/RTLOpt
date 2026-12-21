module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [8:0] t;

    assign t = {1'b0, a} + {1'b0, b} + {8'b0, cin};
    assign sum = t[7:0];
    assign cout = t[8];

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
