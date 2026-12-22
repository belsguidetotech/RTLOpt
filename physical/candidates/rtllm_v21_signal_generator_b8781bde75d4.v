module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg d;

  wire [4:0] e = wave ^ {5{d}};
  wire [3:0] p = {&e[3:0], &e[2:0], &e[1:0], e[0]};
  wire term = p[3] & e[4];

  wire [4:0] en;
  assign en[0] = ~term;
  assign en[1] = p[0] & ~term;
  assign en[2] = p[1] & ~term;
  assign en[3] = p[2] & ~term;
  assign en[4] = p[3] & ~e[4];

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      d <= 1'b0;
      wave <= 5'b00000;
    end
    else begin
      if (term)
        d <= ~d;
      if (en[0])
        wave[0] <= ~wave[0];
      if (en[1])
        wave[1] <= ~wave[1];
      if (en[2])
        wave[2] <= ~wave[2];
      if (en[3])
        wave[3] <= ~wave[3];
      if (en[4])
        wave[4] <= ~wave[4];
    end
  end

endmodule
