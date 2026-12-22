module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg d;
  wire [4:0] u;
  wire [4:0] p;
  wire all_u;
  wire [4:0] tog;

  assign u = wave ^ {5{d}};

  assign p[0] = 1'b1;
  assign p[1] = u[0];
  assign p[2] = p[1] & u[1];
  assign p[3] = p[2] & u[2];
  assign p[4] = p[3] & u[3];
  assign all_u = p[4] & u[4];

  assign tog = p & {5{~all_u}};

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      wave <= 5'b00000;
      d <= 1'b0;
    end
    else begin
      wave <= wave ^ tog;
      d <= d ^ all_u;
    end
  end

endmodule
