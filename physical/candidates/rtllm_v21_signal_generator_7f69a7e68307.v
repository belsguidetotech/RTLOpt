module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg dir;

  wire [4:0] x = wave ^ {5{dir}};
  wire [4:0] t = {&x[3:0], &x[2:0], &x[1:0], x[0], 1'b1};
  wire       term = &x;

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      dir  <= 1'b0;
      wave <= 5'b0;
    end
    else begin
      if (term)
        dir <= ~dir;
      else
        wave <= wave ^ t;
    end
  end

endmodule
