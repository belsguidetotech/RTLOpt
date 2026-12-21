module verified_adder_8bit(
    input  [7:0] a,
    input  [7:0] b,
    input        cin,
    output [7:0] sum,
    output       cout
);

    wire [7:0] p;
    wire [7:0] g;
    wire [8:0] C;

    assign p = a ^ b;
    assign g = a & b;

    assign C[0] = cin;

    assign C[1] = g[0]
                | (p[0] & C[0]);

    assign C[2] = g[1]
                | (p[1] & g[0])
                | (p[1] & p[0] & C[0]);

    assign C[3] = g[2]
                | (p[2] & g[1])
                | (p[2] & p[1] & g[0])
                | (p[2] & p[1] & p[0] & C[0]);

    assign C[4] = g[3]
                | (p[3] & g[2])
                | (p[3] & p[2] & g[1])
                | (p[3] & p[2] & p[1] & g[0])
                | (p[3] & p[2] & p[1] & p[0] & C[0]);

    assign C[5] = g[4]
                | (p[4] & C[4]);

    assign C[6] = g[5]
                | (p[5] & g[4])
                | (p[5] & p[4] & C[4]);

    assign C[7] = g[6]
                | (p[6] & g[5])
                | (p[6] & p[5] & g[4])
                | (p[6] & p[5] & p[4] & C[4]);

    assign C[8] = g[7]
                | (p[7] & g[6])
                | (p[7] & p[6] & g[5])
                | (p[7] & p[6] & p[5] & g[4])
                | (p[7] & p[6] & p[5] & p[4] & C[4]);

    assign sum[0] = p[0] ^ C[0];
    assign sum[1] = p[1] ^ C[1];
    assign sum[2] = p[2] ^ C[2];
    assign sum[3] = p[3] ^ C[3];
    assign sum[4] = p[4] ^ C[4];
    assign sum[5] = p[5] ^ C[5];
    assign sum[6] = p[6] ^ C[6];
    assign sum[7] = p[7] ^ C[7];

    assign cout = C[8];

endmodule
