module verified_adder_16bit (
    input wire [15:0] a,
    input wire [15:0] b,
    input wire Cin,
    output wire [15:0] y,
    output wire Co
);

    wire c8;

    wire [7:0] ph;
    wire [7:0] gh;
    wire [8:0] c0h;
    wire [7:0] pp;
    wire P;
    wire k0;

    add8 add8_inst2 (
        .a(a[7:0]),
        .b(b[7:0]),
        .Cin(Cin),
        .y(y[7:0]),
        .Co(c8)
    );

    assign ph = a[15:8] ^ b[15:8];
    assign gh = a[15:8] & b[15:8];

    assign c0h[0] = 1'b0;
    assign pp[0] = 1'b1;

    genvar i;
    generate
        for (i = 0; i < 8; i = i + 1) begin : hi_chain
            assign c0h[i+1] = gh[i] | (ph[i] & c0h[i]);
            if (i > 0) begin : pfx
                assign pp[i] = pp[i-1] & ph[i-1];
            end
            assign y[8+i] = ph[i] ^ (c0h[i] | (c8 & pp[i]));
        end
    endgenerate

    assign P = pp[7] & ph[7];
    assign k0 = c0h[8];
    assign Co = k0 | (P & c8);

endmodule

module add8 (
    input wire [7:0] a,
    input wire [7:0] b,
    input wire Cin,
    output wire [7:0] y,
    output wire Co
);

    wire [7:0] p;
    wire [8:0] c;

    assign p = a ^ b;
    assign c[0] = Cin;

    genvar i;
    generate
        for (i = 0; i < 8; i = i + 1) begin : fa
            assign y[i] = p[i] ^ c[i];
            assign c[i+1] = (a[i] & b[i]) | (p[i] & c[i]);
        end
    endgenerate

    assign Co = c[8];

endmodule
