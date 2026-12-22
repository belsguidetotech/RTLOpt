module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg s;
  wire [4:0] x;
  wire [5:0] p;
  wire hold;
  wire [4:0] t;

  assign x = wave ^ {5{s}};

  assign p[0] = 1'b1;
  assign p[1] = p[0] & x[0];
  assign p[2] = p[1] & x[1];
  assign p[3] = p[2] & x[2];
  assign p[4] = p[3] & x[3];
  assign p[5] = p[4] & x[4];

  assign hold = p[5];

  assign t = p[4:0] & {5{~hold}};

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      s <= 1'b0;
      wave <= 5'b00000;
    end
    else begin
      s <= s ^ hold;
      wave <= wave ^ t;
    end
  end

endmodule
