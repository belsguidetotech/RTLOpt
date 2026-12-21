module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout
);

    wire [4:0] cl, c0, c1;
    wire [3:0] s0, s1;
    wire [1:0] carry_choices;

    assign cl[0] = cin;
    assign c0[0] = 1'b0;
    assign c1[0] = 1'b1;

    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : fa
            wire [1:0] sum_choices;

            assign {cl[i+1], sum[i]} = a[i] + b[i] + cl[i];
            assign {c0[i+1], s0[i]} = a[i+4] + b[i+4] + c0[i];
            assign {c1[i+1], s1[i]} = a[i+4] + b[i+4] + c1[i];

            assign sum_choices = {s1[i], s0[i]};
            assign sum[i+4] = sum_choices[cl[4]];
        end
    endgenerate

    assign carry_choices = {c1[4], c0[4]};
    assign cout = carry_choices[cl[4]];

endmodule
