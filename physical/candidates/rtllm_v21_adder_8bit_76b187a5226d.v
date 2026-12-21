module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry signals for CLA blocks
    wire [3:0] sum0;      // Sum for bits [3:0]
    wire [3:0] sum1;      // Sum for bits [7:4]
    wire [1:0] carry_select_0; // Carry candidates for block 0 (cin=0, cin=1)
    wire [1:0] carry_select_1; // Carry candidates for block 1 (cin=0, cin=1)
    wire [1:0] propagate_block; // Propagate signals for blocks
    wire [1:0] generate_block;  // Generate signals for blocks
    wire carry_in_0; // Selected carry into block 0 (bits [3:0])
    wire carry_in_1; // Selected carry into block 1 (bits [7:4])

    // Instantiate 4-bit CLA for lower bits [3:0]
    cla_4bit cla_lower (
        .a(a[3:0]),
        .b(b[3:0]),
        .cin(cin),
        .sum(sum0),
        .cout(carry_select_0[1]),
        .cout0(carry_select_0[0]),
        .g(generate_block[0]),
        .p(propagate_block[0])
    );

    // Instantiate 4-bit CLA for upper bits [7:4]
    cla_4bit cla_upper (
        .a(a[7:4]),
        .b(b[7:4]),
        .cin(carry_in_1),
        .sum(sum1),
        .cout(carry_select_1[1]),
        .cout0(carry_select_1[0]),
        .g(generate_block[1]),
        .p(propagate_block[1])
    );

    // Carry-select logic for block 0 (bits [3:0])
    assign carry_in_0 = cin;

    // Carry-select logic for block 1 (bits [7:4])
    // Two candidate carries: one assuming carry-in=0, one assuming carry-in=1
    assign carry_in_1 = propagate_block[0] ? carry_select_0[1] : carry_select_0[0];

    // Final carry-out is the carry-out of the upper block
    assign cout = carry_select_1[1];

    // Concatenate sums
    assign sum = {sum1, sum0};

endmodule

module cla_4bit(
    input [3:0] a, b,
    input cin,
    output [3:0] sum,
    output cout,
    output cout0,
    output g,
    output p);

    // Generate and propagate for each bit
    wire [3:0] gen, prop;
    assign gen = a & b;
    assign prop = a ^ b;

    // Carry lookahead logic
    wire [3:0] c;
    assign c[0] = cin;
    assign c[1] = gen[0] | (prop[0] & c[0]);
    assign c[2] = gen[1] | (prop[1] & gen[0]) | (prop[1] & prop[0] & c[0]);
    assign c[3] = gen[2] | (prop[2] & gen[1]) | (prop[2] & prop[1] & gen[0]) | (prop[2] & prop[1] & prop[0] & c[0]);
    assign cout = gen[3] | (prop[3] & gen[2]) | (prop[3] & prop[2] & gen[1]) | (prop[3] & prop[2] & prop[1] & gen[0]) | (prop[3] & prop[2] & prop[1] & prop[0] & c[0]);

    // Alternative carry-out assuming cin=0 (for carry-select)
    wire c0_1, c0_2, c0_3, c0_4;
    assign c0_1 = gen[0];
    assign c0_2 = gen[1] | (prop[1] & gen[0]);
    assign c0_3 = gen[2] | (prop[2] & gen[1]) | (prop[2] & prop[1] & gen[0]);
    assign c0_4 = gen[3] | (prop[3] & gen[2]) | (prop[3] & prop[2] & gen[1]) | (prop[3] & prop[2] & prop[1] & gen[0]);
    assign cout0 = c0_4;

    // Sum generation
    assign sum[0] = prop[0] ^ c[0];
    assign sum[1] = prop[1] ^ c[1];
    assign sum[2] = prop[2] ^ c[2];
    assign sum[3] = prop[3] ^ c[3];

    // Block generate and propagate
    assign g = gen[3] | (prop[3] & gen[2]) | (prop[3] & prop[2] & gen[1]) | (prop[3] & prop[2] & prop[1] & gen[0]);
    assign p = prop[3] & prop[2] & prop[1] & prop[0];

endmodule
