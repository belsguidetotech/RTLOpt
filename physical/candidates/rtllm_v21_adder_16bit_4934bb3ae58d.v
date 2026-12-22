module verified_adder_16bit (
    input wire [15:0] a,
    input wire [15:0] b,
    input wire Cin,
    output wire [15:0] y,
    output wire Co
);

    wire [15:0] p;
    wire [16:0] c;

    assign p = a ^ b;
    assign c[0] = Cin;

    genvar i;
    generate
        for (i = 0; i < 16; i = i + 1) begin : fa_chain
            assign y[i] = p[i] ^ c[i];
            assign c[i+1] = (a[i] & b[i]) | (p[i] & c[i]);
        end
    endgenerate

    assign Co = c[16];

endmodule
