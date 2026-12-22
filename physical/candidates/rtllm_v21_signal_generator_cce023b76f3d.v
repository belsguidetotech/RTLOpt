module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg [5:0] phase;

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n)
      phase <= 6'b000000;
    else
      phase <= phase + 6'b000001;
  end

  always @(*) begin
    wave = phase[4:0] ^ {5{phase[5]}};
  end

endmodule
