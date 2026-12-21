module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout
);

    wire [4:0] cl, cu;
    wire [3:0] base_sum;
    wire [3:0] prop;
    wire [4:0] prefix;
    wire [4:0] correction;

    assign cl[0] = cin;
    assign cu[0] = 1'b0;
    assign prop = a[7:4] ^ b[7:4];

    assign prefix[0] = 1'b1;
    assign prefix[1] = prop[0];
    assign prefix[2] = prop[1] & prop[0];
    assign prefix[3] = prop[2] & prefix[2];
    assign prefix[4] = (prop[3] & prop[2]) & prefix[2];

    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : fa
            assign {cl[i+1], sum[i]} = a[i] + b[i] + cl[i];
            assign {cu[i+1], base_sum[i]} = a[i+4] + b[i+4] + cu[i];
        end

        for (i = 0; i < 5; i = i + 1) begin : inc
            wire [1:0] choices;

            assign choices = {prefix[i], 1'b0};
            assign correction[i] = choices[cl[4]];
        end
    endgenerate

    assign sum[7:4] = base_sum ^ correction[3:0];
    assign cout = cu[4] ^ correction[4];

endmodule
