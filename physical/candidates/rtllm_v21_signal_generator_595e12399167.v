module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg p;
  wire [4:0] c = wave ^ {5{p}};

  wire [4:0] lo = {&c[3:0], &c[2:0], &c[1:0], c[0], 1'b1};
  wire [4:0] hi = {c[4], &c[4:3], &c[4:2], &c[4:1], &c[4:0]};
  wire [4:0] en = lo & ~hi;
  wire wrap = &c;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      p    <= 1'b0;
      wave <= 5'b00000;
    end
    else begin
      p <= p ^ wrap;
      if (en[0]) wave[0] <= ~wave[0];
      if (en[1]) wave[1] <= ~wave[1];
      if (en[2]) wave[2] <= ~wave[2];
      if (en[3]) wave[3] <= ~wave[3];
      if (en[4]) wave[4] <= ~wave[4];
    end
  end

endmodule
