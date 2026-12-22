module adder_bcd (
    input  [3:0] A,   // First BCD number (0-9)
    input  [3:0] B,   // Second BCD number (0-9)
    input        Cin, // Input carry
    output [3:0] Sum, // BCD sum (0-9)
    output       Cout // Output carry
);
    wire [3:0] s;
    wire       c4;
    wire       t;
    wire       dd;

    // Single shared binary addition
    assign {c4, s} = A + B + Cin;

    // Shared term
    assign t = s[2] | s[1];

    // Correction flag for the Sum network
    assign dd = c4 | (s[3] & t);

    // Conditional +6 correction, low 4 bits only
    assign Sum[0] = s[0];
    assign Sum[1] = s[1] ^ dd;
    assign Sum[2] = s[2] ^ (dd & ~s[1]);
    assign Sum[3] = s[3] ^ (dd & t);

    // Carry out driven from its own expression
    assign Cout = c4 | (s[3] & t);
endmodule
