module adder_ripple #(parameter W=16)(
    input wire [W-1:0] a,b,
    input wire cin,
    output wire [W-1:0] sum,
    output wire cout
);
    wire [W:0] carry;
    assign carry[0] = cin;

    genvar i;
    generate
        for (i=0; i<W; i=i+1) begin: bit_adder
            assign sum[i] = a[i] ^ b[i] ^ carry[i];
            assign carry[i+1] =
                (a[i] & b[i]) |
                (a[i] & carry[i]) |
                (b[i] & carry[i]);
        end
    endgenerate

    assign cout = carry[W];
endmodule
