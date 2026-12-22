module verified_signal_generator(
  input clk,
  input rst_n,
  output reg [4:0] wave
);

  reg [1:0] state;

  wire [4:0] x;
  wire       term;
  wire [4:0] x_inc;
  wire [4:0] wave_next;

  assign x         = wave ^ {5{state[0]}};
  assign term      = &x;
  assign x_inc     = x + 5'd1;
  assign wave_next = x_inc ^ {5{state[0]}};

  always @(posedge clk or negedge rst_n) begin
    if (~rst_n) begin
      state <= 2'b00;
      wave  <= 5'b00000;
    end
    else begin
      if (~state[1]) begin
        if (term)
          state[0] <= ~state[0];
        else
          wave <= wave_next;
      end
    end
  end

endmodule
