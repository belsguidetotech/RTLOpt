module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg dir;

  wire term = &(wave ^ {5{dir}});
  wire [4:0] next_wave = wave + {{4{dir}}, 1'b1};

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      dir <= 1'b0;
      wave <= 5'b00000;
    end
    else begin
      if (term)
        dir <= ~dir;
      else
        wave <= next_wave;
    end
  end

endmodule
