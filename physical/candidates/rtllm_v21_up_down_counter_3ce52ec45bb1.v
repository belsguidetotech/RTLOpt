module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

// Up-direction group all-ones flags
wire p0u;
wire p1u;
wire p2u;
wire g1u;
wire g2u;
wire g3u;

// Down-direction group all-zeros flags
wire p0d;
wire p1d;
wire p2d;
wire g1d;
wire g2d;
wire g3d;

assign p0u = &count[3:0];
assign p1u = &count[7:4];
assign p2u = &count[11:8];
assign g1u = p0u;
assign g2u = p0u & p1u;
assign g3u = p0u & p1u & p2u;

assign p0d = ~(|count[3:0]);
assign p1d = ~(|count[7:4]);
assign p2d = ~(|count[11:8]);
assign g1d = p0d;
assign g2d = p0d & p1d;
assign g3d = p0d & p1d & p2d;

// Up in-group prefixes (all ones)
wire u01;
wire u012;
wire u45;
wire u456;
wire u89;
wire u89a;
wire ucd;
wire ucde;

assign u01   = count[0] & count[1];
assign u012  = u01 & count[2];
assign u45   = count[4] & count[5];
assign u456  = u45 & count[6];
assign u89   = count[8] & count[9];
assign u89a  = u89 & count[10];
assign ucd   = count[12] & count[13];
assign ucde  = ucd & count[14];

// Down in-group prefixes (all zeros)
wire d01;
wire d012;
wire d45;
wire d456;
wire d89;
wire d89a;
wire dcd;
wire dcde;

assign d01   = ~(count[0] | count[1]);
assign d012  = d01 & ~count[2];
assign d45   = ~(count[4] | count[5]);
assign d456  = d45 & ~count[6];
assign d89   = ~(count[8] | count[9]);
assign d89a  = d89 & ~count[10];
assign dcd   = ~(count[12] | count[13]);
assign dcde  = dcd & ~count[14];

// Per-direction carry sets
wire [15:0] cu;
wire [15:0] cd;
wire [15:0] c;
wire [15:0] next_count;

assign cu[0]  = 1'b1;
assign cu[1]  = count[0];
assign cu[2]  = u01;
assign cu[3]  = u012;
assign cu[4]  = g1u;
assign cu[5]  = g1u & count[4];
assign cu[6]  = g1u & u45;
assign cu[7]  = g1u & u456;
assign cu[8]  = g2u;
assign cu[9]  = g2u & count[8];
assign cu[10] = g2u & u89;
assign cu[11] = g2u & u89a;
assign cu[12] = g3u;
assign cu[13] = g3u & count[12];
assign cu[14] = g3u & ucd;
assign cu[15] = g3u & ucde;

assign cd[0]  = 1'b1;
assign cd[1]  = ~count[0];
assign cd[2]  = d01;
assign cd[3]  = d012;
assign cd[4]  = g1d;
assign cd[5]  = g1d & ~count[4];
assign cd[6]  = g1d & d45;
assign cd[7]  = g1d & d456;
assign cd[8]  = g2d;
assign cd[9]  = g2d & ~count[8];
assign cd[10] = g2d & d89;
assign cd[11] = g2d & d89a;
assign cd[12] = g3d;
assign cd[13] = g3d & ~count[12];
assign cd[14] = g3d & dcd;
assign cd[15] = g3d & dcde;

assign c[0] = 1'b1;
assign c[15:1] = up_down ? cu[15:1] : cd[15:1];

assign next_count = count ^ c;

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= next_count;
    end
end

endmodule
