module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg d;

  wire [4:0] e = wave ^ {5{d}};
  wire [4:0] t = {&e[3:0], &e[2:0], &e[1:0], e[0], 1'b1};
  wire term = &e;

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      d <= 1'b0;
      wave <= 5'b00000;
    end
    else begin
      d <= d ^ term;
      if (!term)
        wave <= wave ^ t;
    end
  end

endmodule
