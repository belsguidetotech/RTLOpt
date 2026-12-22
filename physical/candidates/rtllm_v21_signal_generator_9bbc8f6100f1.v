module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg dir;

  wire [4:0] x = wave ^ {5{dir}};
  wire c1 = x[0];
  wire c2 = c1 & x[1];
  wire c3 = c2 & x[2];
  wire c4 = c3 & x[3];
  wire term = c4 & x[4];
  wire [4:0] nxt = {wave[4] ^ c4, wave[3] ^ c3, wave[2] ^ c2, wave[1] ^ c1, ~wave[0]};

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      dir <= 1'b0;
      wave <= 5'b00000;
    end
    else if (term) begin
      dir <= ~dir;
    end
    else begin
      wave <= nxt;
    end
  end

endmodule
