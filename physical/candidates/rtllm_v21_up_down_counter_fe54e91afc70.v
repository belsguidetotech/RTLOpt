module up_down_counter (
    input wire clk,
    input wire reset,
    input wire up_down,
    output reg [15:0] count
);

wire [15:0] d;
wire [15:0] toggle;
wire [15:0] next_count;

// Direction-conditioned bits: all ones in d means carry/borrow propagates
assign d = count ^ {16{~up_down}};

// Group ANDs for nibbles 0..2
wire g0;
wire g1;
wire g2;
assign g0 = &d[3:0];
assign g1 = &d[7:4];
assign g2 = &d[11:8];

// Group prefix terms
wire [3:0] pg;
assign pg[0] = 1'b1;
assign pg[1] = g0;
assign pg[2] = g0 & g1;
assign pg[3] = pg[2] & g2;

// Local prefixes within each nibble (shared sub-terms)
wire a2_0, a3_0;
wire a2_1, a3_1;
wire a2_2, a3_2;
wire a2_3, a3_3;

assign a2_0 = d[0] & d[1];
assign a3_0 = a2_0 & d[2];
assign a2_1 = d[4] & d[5];
assign a3_1 = a2_1 & d[6];
assign a2_2 = d[8] & d[9];
assign a3_2 = a2_2 & d[10];
assign a2_3 = d[12] & d[13];
assign a3_3 = a2_3 & d[14];

// Toggle mask
assign toggle[0]  = 1'b1;
assign toggle[1]  = d[0];
assign toggle[2]  = a2_0;
assign toggle[3]  = a3_0;

assign toggle[4]  = pg[1];
assign toggle[5]  = pg[1] & d[4];
assign toggle[6]  = pg[1] & a2_1;
assign toggle[7]  = pg[1] & a3_1;

assign toggle[8]  = pg[2];
assign toggle[9]  = pg[2] & d[8];
assign toggle[10] = pg[2] & a2_2;
assign toggle[11] = pg[2] & a3_2;

assign toggle[12] = pg[3];
assign toggle[13] = pg[3] & d[12];
assign toggle[14] = pg[3] & a2_3;
assign toggle[15] = pg[3] & a3_3;

assign next_count = count ^ toggle;

always @(posedge clk or posedge reset)
begin
    if (reset) begin
        count <= 16'b0;
    end else begin
        count <= next_count;
    end
end

endmodule
