module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] U;
wire [15:0] Z;
wire [15:0] t;
wire [3:0]  GU;
wire [3:0]  GZ;
wire [3:0]  CU;
wire [3:0]  CZ;

assign CU[0] = 1'b1;
assign CU[1] = GU[0];
assign CU[2] = GU[0] & GU[1];
assign CU[3] = GU[0] & GU[1] & GU[2];

assign CZ[0] = 1'b1;
assign CZ[1] = GZ[0];
assign CZ[2] = GZ[0] & GZ[1];
assign CZ[3] = GZ[0] & GZ[1] & GZ[2];

genvar k;
generate
    for (k = 0; k < 4; k = k + 1) begin : gen_nibble
        assign GU[k] = &count[4*k+3:4*k];
        assign GZ[k] = ~|count[4*k+3:4*k];

        assign U[4*k]   = CU[k];
        assign U[4*k+1] = CU[k] & count[4*k];
        assign U[4*k+2] = CU[k] & count[4*k] & count[4*k+1];
        assign U[4*k+3] = CU[k] & count[4*k] & count[4*k+1] & count[4*k+2];

        assign Z[4*k]   = CZ[k];
        assign Z[4*k+1] = CZ[k] & ~count[4*k];
        assign Z[4*k+2] = CZ[k] & ~count[4*k] & ~count[4*k+1];
        assign Z[4*k+3] = CZ[k] & ~count[4*k] & ~count[4*k+1] & ~count[4*k+2];
    end
endgenerate

assign t[0] = 1'b1;

genvar i;
generate
    for (i = 1; i < 16; i = i + 1) begin : gen_sel
        assign t[i] = up_down ? U[i] : Z[i];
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
