module fixed_point_adder #(
    parameter Q = 15,
    parameter N = 32
    )
    (
    input  [N-1:0] a,
    input  [N-1:0] b,
    output [N-1:0] c
    );

    wire           sa;
    wire           sb;
    wire           diff;
    wire [N-2:0]   A;
    wire [N-2:0]   B;
    wire [N-1:0]   bx;
    wire [N-1:0]   S;
    wire           lt;
    wire           neq;
    wire [N-2:0]   negS;
    wire [N-2:0]   mag;
    wire           sign_diff;
    wire           sign_out;

    assign sa   = a[N-1];
    assign sb   = b[N-1];
    assign diff = sa ^ sb;
    assign A    = a[N-2:0];
    assign B    = b[N-2:0];

    // Shared adder/subtractor: A+B when signs match, A-B when they differ
    assign bx = {1'b0, B} ^ {N{diff}};
    assign S  = {1'b0, A} + bx + {{(N-1){1'b0}}, diff};

    // Borrow of the zero-extended subtract indicates A < B
    assign lt  = diff & S[N-1];
    assign neq = (A != B);

    // Conditional negate (N-1 bits) to obtain |A-B|
    assign negS = ~S[N-2:0] + 1'b1;
    assign mag  = lt ? negS : S[N-2:0];

    // Sign decoupled from the magnitude datapath
    assign sign_diff = sa ? (~lt & neq) : lt;
    assign sign_out  = diff ? sign_diff : sa;

    assign c = {sign_out, mag};

endmodule
