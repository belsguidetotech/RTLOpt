module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg p;
  wire [4:0] c    = wave ^ {5{p}};
  wire       wrap = &c;
  wire [4:0] t    = {&c[3:0], &c[2:0], &c[1:0], c[0], 1'b1};

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      p    <= 1'b0;
      wave <= 5'b00000;
    end
    else begin
      p <= p ^ wrap;
      if (!wrap)
        wave <= wave ^ t;
    end
  end

endmodule
