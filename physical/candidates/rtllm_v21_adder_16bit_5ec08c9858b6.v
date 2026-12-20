module verified_adder_16bit (
    input wire [15:0] a,
    input wire [15:0] b,
    input wire Cin,
    output wire [15:0] y,
    output wire Co
);

    wire [15:0] p, g;
    wire [16:0] C;

    // Generate propagate (p) and generate (g) signals
    genvar i;
    for (i = 0; i < 16; i = i + 1) begin : gen_pg
        assign p[i] = a[i] ^ b[i];
        assign g[i] = a[i] & b[i];
    end

    // Carry generation logic
    assign C[0] = Cin;
    assign C[1] = g[0] | (p[0] & C[0]);
    assign C[2] = g[1] | (p[1] & C[1]);
    assign C[3] = g[2] | (p[2] & C[2]);
    assign C[4] = g[3] | (p[3] & C[3]);
    assign C[5] = g[4] | (p[4] & C[4]);
    assign C[6] = g[5] | (p[5] & C[5]);
    assign C[7] = g[6] | (p[6] & C[6]);
    assign C[8] = g[7] | (p[7] & C[7]);
    assign C[9] = g[8] | (p[8] & C[8]);
    assign C[10] = g[9] | (p[9] & C[9]);
    assign C[11] = g[10] | (p[10] & C[10]);
    assign C[12] = g[11] | (p[11] & C[11]);
    assign C[13] = g[12] | (p[12] & C[12]);
    assign C[14] = g[13] | (p[13] & C[13]);
    assign C[15] = g[14] | (p[14] & C[14]);
    assign C[16] = g[15] | (p[15] & C[15]);

    // Sum generation
    assign y = p ^ C[15:0];
    assign Co = C[16];

endmodule
