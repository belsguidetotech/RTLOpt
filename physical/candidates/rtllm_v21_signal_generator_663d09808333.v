module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg [5:0] cnt;

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n)
      cnt <= 6'b0;
    else
      cnt <= cnt + 6'd1;
  end

  always @* begin
    wave = cnt[4:0] ^ {5{cnt[5]}};
  end

endmodule
