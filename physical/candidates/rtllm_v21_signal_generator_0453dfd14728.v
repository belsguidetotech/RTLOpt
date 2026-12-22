module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg dir;

  wire [4:0] x = wave ^ {5{dir}};
  wire [4:0] c = {&x[3:0], &x[2:0], &x[1:0], x[0], 1'b1};
  wire t = &x;

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      dir  <= 1'b0;
      wave <= 5'b00000;
    end
    else if (t) begin
      dir <= ~dir;
    end
    else begin
      wave <= wave ^ c;
    end
  end

endmodule
