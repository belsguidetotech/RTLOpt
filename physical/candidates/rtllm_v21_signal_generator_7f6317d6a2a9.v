module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg [5:0] cnt;

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      cnt <= 6'b000000;
    end
    else begin
      cnt <= cnt + 6'b000001;
    end
  end

  always @* begin
    wave = cnt[4:0] ^ {5{cnt[5]}};
  end

endmodule
