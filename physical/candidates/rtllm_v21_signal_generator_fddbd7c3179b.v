module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg dir;

  wire [4:0] x = wave ^ {5{dir}};
  wire [5:0] c;

  assign c[0] = 1'b1;
  assign c[1] = c[0] & x[0];
  assign c[2] = c[1] & x[1];
  assign c[3] = c[2] & x[2];
  assign c[4] = c[3] & x[3];
  assign c[5] = c[4] & x[4];

  wire [4:0] nxt = wave ^ c[4:0];

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      dir <= 1'b0;
      wave <= 5'b0;
    end
    else begin
      if (c[5])
        dir <= ~dir;
      else
        wave <= nxt;
    end
  end

endmodule
