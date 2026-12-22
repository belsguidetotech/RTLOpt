module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg [5:0] c;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      c <= 6'd0;
    end
    else begin
      c <= c + 6'd1;
    end
  end

  always @* begin
    wave = c[4:0] ^ {5{c[5]}};
  end

endmodule
