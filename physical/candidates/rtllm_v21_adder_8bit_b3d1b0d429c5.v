module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    wire [7:0] p;
    wire [7:0] g;
    wire [7:0] G0, P0;
    wire [7:0] G1, P1;
    wire [7:0] G2, P2;
    wire [7:0] G3;

    assign p = a ^ b;
    assign g = a & b;

    // Fold cin into bit 0 generate term
    assign G0 = {g[7:1], (g[0] | (p[0] & cin))};
    assign P0 = {p[7:1], 1'b0};

    // Kogge-Stone prefix levels
    assign G1 = G0 | (P0 & {G0[6:0], 1'b0});
    assign P1 = P0 & {P0[6:0], 1'b0};

    assign G2 = G1 | (P1 & {G1[5:0], 2'b00});
    assign P2 = P1 & {P1[5:0], 2'b00};

    assign G3 = G2 | (P2 & {G2[3:0], 4'b0000});

    assign sum  = p ^ {G3[6:0], cin};
    assign cout = G3[7];

endmodule

module full_adder (input a, b, cin, output sum, cout);
    assign {cout, sum} = a + b + cin;
endmodule
