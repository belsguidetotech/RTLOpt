module fixed_point_subtractor #(
	parameter Q = 15,
	parameter N = 32
	)
	(
    input [N-1:0] a,
    input [N-1:0] b,
    output [N-1:0] c
    );

wire sa;
wire sb;
wire sub;
wire [N-2:0] A;
wire [N-2:0] B;
wire [N-2:0] cin;
wire [N-2:0] m;
wire [N-2:0] x;
wire [N-1:0] o_ext;
wire [N-2:0] o;
wire zero_sum;
wire gt;
wire s;

assign sa = a[N-1];
assign sb = b[N-1];
assign sub = ~(sa ^ sb);
assign A = a[N-2:0];
assign B = b[N-2:0];
assign cin = sub;

// single shared conditional-invert adder/subtractor
assign m = A + (B ^ {(N-1){sub}}) + cin;

// carry-free test for (A+B) mod 2^(N-1) == 0
assign x = A ^ B;
assign o_ext = {(A | B), 1'b0};
assign o = o_ext[N-2:0];
assign zero_sum = ~(|(x ^ o));

assign gt = (A > B);

assign s = sub ? sa : (~zero_sum & ~(sa ^ gt));

assign c = {s, m};

endmodule
