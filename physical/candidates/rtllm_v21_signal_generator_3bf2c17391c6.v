module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg dir;

  wire [4:0] x = wave ^ {5{dir}};
  wire term = &x;
  wire [4:0] nxt = (x + 5'd1) ^ {5{dir}};

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      dir <= 1'b0;
      wave <= 5'b0;
    end
    else begin
      if (term)
        dir <= ~dir;
      else
        wave <= nxt;
    end
  end

endmodule
