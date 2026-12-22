module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg dir;

  wire [4:0] x   = wave ^ {5{dir}};
  wire [5:0] inc = {1'b0, x} + 6'd1;
  wire       term = inc[5];

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      dir  <= 1'b0;
      wave <= 5'b0;
    end
    else begin
      if (term)
        dir <= ~dir;
      else
        wave <= inc[4:0] ^ {5{dir}};
    end
  end

endmodule
