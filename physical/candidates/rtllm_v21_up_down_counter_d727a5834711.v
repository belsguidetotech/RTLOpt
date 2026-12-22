module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

// Per-nibble all-ones and all-zeros group terms
wire [3:0] go;
wire [3:0] gz;

assign go[0] = &count[3:0];
assign go[1] = &count[7:4];
assign go[2] = &count[11:8];
assign go[3] = &count[15:12];

assign gz[0] = ~|count[3:0];
assign gz[1] = ~|count[7:4];
assign gz[2] = ~|count[11:8];
assign gz[3] = ~|count[15:12];

// Group prefixes (nibbles below nibble k)
wire [3:0] cpo;
wire [3:0] cpz;

assign cpo[0] = 1'b1;
assign cpo[1] = go[0];
assign cpo[2] = go[0] & go[1];
assign cpo[3] = go[0] & go[1] & go[2];

assign cpz[0] = 1'b1;
assign cpz[1] = gz[0];
assign cpz[2] = gz[0] & gz[1];
assign cpz[3] = gz[0] & gz[1] & gz[2];

// Local prefixes within each nibble, ones
wire [3:0] lo0;
wire [3:0] lo1;
wire [3:0] lo2;
wire [3:0] lo3;

assign lo0[0] = 1'b1;
assign lo0[1] = count[0];
assign lo0[2] = count[0] & count[1];
assign lo0[3] = count[0] & count[1] & count[2];

assign lo1[0] = 1'b1;
assign lo1[1] = count[4];
assign lo1[2] = count[4] & count[5];
assign lo1[3] = count[4] & count[5] & count[6];

assign lo2[0] = 1'b1;
assign lo2[1] = count[8];
assign lo2[2] = count[8] & count[9];
assign lo2[3] = count[8] & count[9] & count[10];

assign lo3[0] = 1'b1;
assign lo3[1] = count[12];
assign lo3[2] = count[12] & count[13];
assign lo3[3] = count[12] & count[13] & count[14];

// Local prefixes within each nibble, zeros
wire [3:0] lz0;
wire [3:0] lz1;
wire [3:0] lz2;
wire [3:0] lz3;

assign lz0[0] = 1'b1;
assign lz0[1] = ~count[0];
assign lz0[2] = ~(count[0] | count[1]);
assign lz0[3] = ~(count[0] | count[1] | count[2]);

assign lz1[0] = 1'b1;
assign lz1[1] = ~count[4];
assign lz1[2] = ~(count[4] | count[5]);
assign lz1[3] = ~(count[4] | count[5] | count[6]);

assign lz2[0] = 1'b1;
assign lz2[1] = ~count[8];
assign lz2[2] = ~(count[8] | count[9]);
assign lz2[3] = ~(count[8] | count[9] | count[10]);

assign lz3[0] = 1'b1;
assign lz3[1] = ~count[12];
assign lz3[2] = ~(count[12] | count[13]);
assign lz3[3] = ~(count[12] | count[13] | count[14]);

// Full prefixes
wire [15:0] o;
wire [15:0] z;
wire [15:0] t;

assign o[3:0]   = {4{cpo[0]}} & lo0;
assign o[7:4]   = {4{cpo[1]}} & lo1;
assign o[11:8]  = {4{cpo[2]}} & lo2;
assign o[15:12] = {4{cpo[3]}} & lo3;

assign z[3:0]   = {4{cpz[0]}} & lz0;
assign z[7:4]   = {4{cpz[1]}} & lz1;
assign z[11:8]  = {4{cpz[2]}} & lz2;
assign z[15:12] = {4{cpz[3]}} & lz3;

// Late direction select
assign t = up_down ? o : z;

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= count ^ t;
    end
end

endmodule
