module verified_adder_16bit (
    input wire [15:0] a,
    input wire [15:0] b,
    input wire Cin,
    output wire [15:0] y,
    output wire Co
);

    wire Co_temp;

    add8 add8_inst1 (
        .a(a[15:8]),
        .b(b[15:8]),
        .Cin(Co_temp), 
        .y(y[15:8]),
        .Co(Co)
    );

    add8 add8_inst2 (
        .a(a[7:0]),
        .b(b[7:0]),
        .Cin(Cin),
        .y(y[7:0]),
        .Co(Co_temp)
    ); 

endmodule

module add8 (
    input wire [7:0] a,
    input wire [7:0] b,
    input wire Cin,
    output wire [7:0] y,
    output wire Co
);

    wire [7:0] p, g;
    wire [8:0] C;

    // Generate propagate (p) and generate (g) signals
    genvar i;
    for (i = 0; i < 8; i = i + 1) begin : gen_pg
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

    // Sum generation
    assign y = p ^ C[7:0];
    assign Co = C[8];

endmodule

module add4 (
    input wire [3:0] a,
    input wire [3:0] b,
    input wire Cin,
    output wire [3:0] y,
    output wire Co
);

    wire [3:0] p, g;
    wire [4:0] C;

    // Generate propagate (p) and generate (g) signals
    genvar i;
    for (i = 0; i < 4; i = i + 1) begin : gen_pg
        assign p[i] = a[i] ^ b[i];
        assign g[i] = a[i] & b[i];
    end

    // Carry generation logic
    assign C[0] = Cin;
    assign C[1] = g[0] | (p[0] & C[0]);
    assign C[2] = g[1] | (p[1] & C[1]);
    assign C[3] = g[2] | (p[2] & C[2]);
    assign C[4] = g[3] | (p[3] & C[3]);

    // Sum generation
    assign y = p ^ C[3:0];
    assign Co = C[4];

endmodule

module add2 (
    input wire [1:0] a,
    input wire [1:0] b,
    input wire Cin,
    output wire [1:0] y,
    output wire Co
);

    wire [1:0] p, g;
    wire [2:0] C;

    // Generate propagate (p) and generate (g) signals
    genvar i;
    for (i = 0; i < 2; i = i + 1) begin : gen_pg
        assign p[i] = a[i] ^ b[i];
        assign g[i] = a[i] & b[i];
    end

    // Carry generation logic
    assign C[0] = Cin;
    assign C[1] = g[0] | (p[0] & C[0]);
    assign C[2] = g[1] | (p[1] & C[1]);

    // Sum generation
    assign y = p ^ C[1:0];
    assign Co = C[2];

endmodule

module add1 (
    input wire a,
    input wire b,
    input wire Cin,
    output wire y,
    output wire Co
);

    assign y = a ^ b ^ Cin;
    assign Co = (a & b) | (Cin & (a ^ b));

endmodule
