module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg [5:0] p;

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n)
      p <= 6'b000000;
    else
      p <= p + 6'd1;
  end

  always @* begin
    wave = p[4:0] ^ {5{p[5]}};
  end

endmodule
