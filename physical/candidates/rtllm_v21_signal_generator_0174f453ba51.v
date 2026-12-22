module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg dir;
  wire term;
  wire [4:0] step;

  assign term = &(wave ^ {5{dir}});
  assign step = {dir, dir, dir, dir, 1'b1};

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      dir  <= 1'b0;
      wave <= 5'b00000;
    end
    else begin
      if (term)
        dir <= ~dir;
      else
        wave <= wave + step;
    end
  end

endmodule
