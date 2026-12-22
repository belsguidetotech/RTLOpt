module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] o;
wire [15:0] z;
wire [15:0] toggle;

wire [3:0] go;
wire [3:0] gz;
wire [3:0] cin_o;
wire [3:0] cin_z;

wire [3:0] po1;
wire [3:0] po2;
wire [3:0] po3;
wire [3:0] pz1;
wire [3:0] pz2;
wire [3:0] pz3;

genvar k;
generate
    for (k = 0; k < 4; k = k + 1) begin : gen_grp
        assign po1[k] = count[4*k];
        assign po2[k] = count[4*k] & count[4*k+1];
        assign po3[k] = po2[k] & count[4*k+2];
        assign go[k]  = po3[k] & count[4*k+3];

        assign pz1[k] = ~count[4*k];
        assign pz2[k] = ~(count[4*k] | count[4*k+1]);
        assign pz3[k] = pz2[k] & ~count[4*k+2];
        assign gz[k]  = pz3[k] & ~count[4*k+3];

        assign o[4*k]   = cin_o[k];
        assign o[4*k+1] = cin_o[k] & po1[k];
        assign o[4*k+2] = cin_o[k] & po2[k];
        assign o[4*k+3] = cin_o[k] & po3[k];

        assign z[4*k]   = cin_z[k];
        assign z[4*k+1] = cin_z[k] & pz1[k];
        assign z[4*k+2] = cin_z[k] & pz2[k];
        assign z[4*k+3] = cin_z[k] & pz3[k];
    end
endgenerate

assign cin_o[0] = 1'b1;
assign cin_o[1] = go[0];
assign cin_o[2] = go[0] & go[1];
assign cin_o[3] = cin_o[2] & go[2];

assign cin_z[0] = 1'b1;
assign cin_z[1] = gz[0];
assign cin_z[2] = gz[0] & gz[1];
assign cin_z[3] = cin_z[2] & gz[2];

assign toggle[0] = 1'b1;

generate
    for (k = 1; k < 16; k = k + 1) begin : gen_sel
        assign toggle[k] = up_down ? o[k] : z[k];
    end
endgenerate

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= count ^ toggle;
    end
end

endmodule
