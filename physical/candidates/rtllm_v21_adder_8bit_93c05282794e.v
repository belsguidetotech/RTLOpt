module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);
    
    wire [8:0] c;

    genvar i;
    for (i = 0; i < 8; i = i + 1) begin : gen_fa
        if (i == 0) begin : first_fa
            full_adder FA (.a(a[i]), .b(b[i]), .cin(cin), .sum(sum[i]), .cout(c[i]));
        end else begin : subsequent_fa
            full_adder FA (.a(a[i]), .b(b[i]), .cin(c[i-1]), .sum(sum[i]), .cout(c[i]));
        end
    end

    assign cout = c[7]; 
endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
