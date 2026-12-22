module verified_pe(
    input clk,
    input rst,
    input [31:0] a,
    input [31:0] b,

    output [31:0] c
);

reg [31:0] cc;
assign c = cc;

wire [31:0] prod;
assign prod = a * b;

wire [31:0] next_cc;
assign next_cc = cc + prod;

always @(posedge clk or posedge rst)
begin
  if (rst)
  begin
    cc <= 0;
  end
  else
  begin
    cc <= next_cc;
  end
end

endmodule
