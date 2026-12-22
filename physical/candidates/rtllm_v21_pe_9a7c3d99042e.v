module verified_pe(
    input clk,
    input rst,
    input [31:0] a,
    input [31:0] b,

    output [31:0] c
);

reg [31:0] cc;
assign c = cc;

wire [31:0] prod = a * b;
wire [31:0] nxt = cc + prod;

always @(posedge clk or posedge rst)
begin
  if (rst)
  begin
    cc <= 32'b0;
  end
  else
  begin
    cc <= nxt;
  end
end

endmodule
