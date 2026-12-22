module multi_8bit (
  input [7:0] A,
  input [7:0] B,
  output reg [15:0] product
);

  wire [15:0] pp0;
  wire [15:0] pp1;
  wire [15:0] pp2;
  wire [15:0] pp3;
  wire [15:0] pp4;
  wire [15:0] pp5;
  wire [15:0] pp6;
  wire [15:0] pp7;

  wire [15:0] A16;
  assign A16 = {8'b0, A};

  assign pp0 = (A16 & {16{B[0]}});
  assign pp1 = (A16 & {16{B[1]}}) << 1;
  assign pp2 = (A16 & {16{B[2]}}) << 2;
  assign pp3 = (A16 & {16{B[3]}}) << 3;
  assign pp4 = (A16 & {16{B[4]}}) << 4;
  assign pp5 = (A16 & {16{B[5]}}) << 5;
  assign pp6 = (A16 & {16{B[6]}}) << 6;
  assign pp7 = (A16 & {16{B[7]}}) << 7;

  wire [15:0] s01;
  wire [15:0] s23;
  wire [15:0] s45;
  wire [15:0] s67;
  wire [15:0] s0123;
  wire [15:0] s4567;

  assign s01 = pp0 + pp1;
  assign s23 = pp2 + pp3;
  assign s45 = pp4 + pp5;
  assign s67 = pp6 + pp7;
  assign s0123 = s01 + s23;
  assign s4567 = s45 + s67;

  always @* begin
    product = s0123 + s4567;
  end

endmodule
