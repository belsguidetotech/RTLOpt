module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg [5:0] c;

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n)
      c <= 6'b000000;
    else
      c <= c + 6'b000001;
  end

  always @* begin
    if (c[5])
      wave = ~c[4:0];
    else
      wave = c[4:0];
  end

endmodule
