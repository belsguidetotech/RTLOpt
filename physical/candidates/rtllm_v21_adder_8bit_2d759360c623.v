module verified_adder_8bit(
    input [7:0] a, b,
    input cin,
    output [7:0] sum,
    output cout);

    // Per-bit propagate (XOR form) and generate
    wire [7:0] pp;
    wire [7:0] gg;

    assign pp = a ^ b;
    assign gg = a & b;

    // Group propagate / generate for the low nibble (bits 3..0)
    wire grp_p_lo;
    wire grp_g_lo;

    assign grp_p_lo = pp[3] & pp[2] & pp[1] & pp[0];
    assign grp_g_lo = gg[3]
                    | (pp[3] & gg[2])
                    | (pp[3] & pp[2] & gg[1])
                    | (pp[3] & pp[2] & pp[1] & gg[0]);

    // Group propagate / generate for the high nibble (bits 7..4)
    wire grp_p_hi;
    wire grp_g_hi;

    assign grp_p_hi = pp[7] & pp[6] & pp[5] & pp[4];
    assign grp_g_hi = gg[7]
                    | (pp[7] & gg[6])
                    | (pp[7] & pp[6] & gg[5])
                    | (pp[7] & pp[6] & pp[5] & gg[4]);

    // Carry INTO each bit position
    wire [7:0] cy;

    // Low nibble: local ripple from cin
    assign cy[0] = cin;
    assign cy[1] = gg[0] | (pp[0] & cy[0]);
    assign cy[2] = gg[1] | (pp[1] & cy[1]);
    assign cy[3] = gg[2] | (pp[2] & cy[2]);

    // Nibble boundary carry by lookahead
    assign cy[4] = grp_g_lo | (grp_p_lo & cin);

    // High nibble: local ripple from the lookahead boundary carry
    assign cy[5] = gg[4] | (pp[4] & cy[4]);
    assign cy[6] = gg[5] | (pp[5] & cy[5]);
    assign cy[7] = gg[6] | (pp[6] & cy[6]);

    // Sum bits
    assign sum = pp ^ cy;

    // Carry-out from high group lookahead, reusing the boundary carry
    assign cout = grp_g_hi | (grp_p_hi & cy[4]);

endmodule
