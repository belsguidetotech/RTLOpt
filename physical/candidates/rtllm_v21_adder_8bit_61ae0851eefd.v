module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Generate and Propagate signals for each bit
    wire [7:0] g, p;
    genvar i;
    generate
        for (i = 0; i < 8; i = i + 1) begin : gen_gp
            assign g[i] = a[i] & b[i];
            assign p[i] = a[i] ^ b[i];
        end
    endgenerate

    // Carry lookahead logic for 4-bit blocks
    // Block 0: bits [3:0]
    wire c0, c1, c2, c3, c4_0; // c4_0 is carry out from block 0 assuming cin=0
    wire c4_1; // carry out from block 0 assuming cin=1 (for carry-select)
    
    // Carry logic for block 0 (bits 0-3)
    assign c0 = cin;
    assign c1 = g[0] | (p[0] & c0);
    assign c2 = g[1] | (p[1] & g[0]) | (p[1] & p[0] & c0);
    assign c3 = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & c0);
    assign c4_0 = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & c0);
    assign c4_1 = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0]); // c0=1 case

    // Block 1: bits [7:4]
    wire c4, c5, c6, c7, cout_temp;
    wire c8_0, c8_1; // carry out from block 1 assuming carry-in=0 or 1
    
    // Use c4_0 and c4_1 to select actual carry into block 1
    assign c4 = cin ? c4_1 : c4_0;
    
    // Carry logic for block 1 (bits 4-7)
    assign c5 = g[4] | (p[4] & c4);
    assign c6 = g[5] | (p[5] & g[4]) | (p[5] & p[4] & c4);
    assign c7 = g[6] | (p[6] & g[5]) | (p[6] & p[5] & g[4]) | (p[6] & p[5] & p[4] & c4);
    assign c8_0 = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5]) | (p[7] & p[6] & p[5] & g[4]) | (p[7] & p[6] & p[5] & p[4] & c4);
    assign c8_1 = g[7] | (p[7] & g[6]) | (p[7] & p[6] & g[5]) | (p[7] & p[6] & p[5] & g[4]) | (p[7] & p[6] & p[5] & p[4]); // c4=1 case
    
    // Final carry-out
    assign cout = c8_0;

    // Sum generation
    assign sum[0] = p[0] ^ c0;
    assign sum[1] = p[1] ^ c1;
    assign sum[2] = p[2] ^ c2;
    assign sum[3] = p[3] ^ c3;
    assign sum[4] = p[4] ^ c4;
    assign sum[5] = p[5] ^ c5;
    assign sum[6] = p[6] ^ c6;
    assign sum[7] = p[7] ^ c7;

endmodule
