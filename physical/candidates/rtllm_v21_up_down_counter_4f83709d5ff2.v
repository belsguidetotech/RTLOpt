module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

    // Dual-rail prefix networks built directly from raw count bits
    // A[i] = &count[i-1:0]  (all ones below bit i, increment carry)
    // Z[i] = ~|count[i-1:0] (all zeros below bit i, decrement borrow)
    wire [15:0] A;
    wire [15:0] Z;
    wire [15:0] t;

    // Pair terms (bits 2k+1:2k)
    wire [7:0] pa;
    wire [7:0] pz;

    // 4-bit group terms
    wire [3:0] qa;
    wire [3:0] qz;

    // Group prefixes (exclusive): GA[k] = all ones in groups below k
    wire [3:0] GA;
    wire [3:0] GZ;

    genvar j;
    generate
        for (j = 0; j < 8; j = j + 1) begin : g_pair
            assign pa[j] = count[2*j+1] & count[2*j];
            assign pz[j] = ~(count[2*j+1] | count[2*j]);
        end
        for (j = 0; j < 4; j = j + 1) begin : g_quad
            assign qa[j] = pa[2*j+1] & pa[2*j];
            assign qz[j] = pz[2*j+1] & pz[2*j];
        end
    endgenerate

    assign GA[0] = 1'b1;
    assign GA[1] = qa[0];
    assign GA[2] = qa[1] & qa[0];
    assign GA[3] = qa[2] & qa[1] & qa[0];

    assign GZ[0] = 1'b1;
    assign GZ[1] = qz[0];
    assign GZ[2] = qz[1] & qz[0];
    assign GZ[3] = qz[2] & qz[1] & qz[0];

    genvar k;
    generate
        for (k = 0; k < 4; k = k + 1) begin : g_grp
            // local prefix within a 4-bit group
            assign A[4*k]   = GA[k];
            assign A[4*k+1] = GA[k] & count[4*k];
            assign A[4*k+2] = GA[k] & pa[2*k];
            assign A[4*k+3] = GA[k] & pa[2*k] & count[4*k+2];

            assign Z[4*k]   = GZ[k];
            assign Z[4*k+1] = GZ[k] & ~count[4*k];
            assign Z[4*k+2] = GZ[k] & pz[2*k];
            assign Z[4*k+3] = GZ[k] & pz[2*k] & ~count[4*k+2];
        end
    endgenerate

    assign t[0] = 1'b1;

    generate
        for (k = 1; k < 16; k = k + 1) begin : g_sel
            assign t[k] = up_down ? A[k] : Z[k];
        end
    endgenerate

    always @(posedge clk or posedge reset)
    begin
        if (reset) begin
            count <= 16'b0;
        end else begin
            count <= count ^ t;
        end
    end

endmodule
