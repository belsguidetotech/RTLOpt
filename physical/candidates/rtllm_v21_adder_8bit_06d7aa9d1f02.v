module verified_adder_8bit(
    input [7:0] a, b, 
    input cin, 
    output [7:0] sum, 
    output cout);

    // Internal carry signals for lower and upper blocks
    wire [3:0] c_lower;
    wire [3:0] c_upper_0;
    wire [3:0] c_upper_1;
    wire [3:0] sum_lower;
    wire [3:0] sum_upper_0;
    wire [3:0] sum_upper_1;

    // Lower 4-bit block (bits [3:0])
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_lower
            if (i == 0) begin
                assign sum_lower[i] = a[i] ^ b[i] ^ cin;
                assign c_lower[i] = (a[i] & b[i]) | (a[i] ^ b[i]) & cin;
            end else begin
                assign sum_lower[i] = a[i] ^ b[i] ^ c_lower[i-1];
                assign c_lower[i] = (a[i] & b[i]) | (a[i] ^ b[i]) & c_lower[i-1];
            end
        end
    endgenerate

    // Upper 4-bit block assuming carry-in = 0 (bits [7:4])
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_upper_0
            if (i == 0) begin
                assign sum_upper_0[i] = a[4+i] ^ b[4+i] ^ 1'b0;
                assign c_upper_0[i] = (a[4+i] & b[4+i]) | (a[4+i] ^ b[4+i]) & 1'b0;
            end else begin
                assign sum_upper_0[i] = a[4+i] ^ b[4+i] ^ c_upper_0[i-1];
                assign c_upper_0[i] = (a[4+i] & b[4+i]) | (a[4+i] ^ b[4+i]) & c_upper_0[i-1];
            end
        end
    endgenerate

    // Upper 4-bit block assuming carry-in = 1 (bits [7:4])
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_upper_1
            if (i == 0) begin
                assign sum_upper_1[i] = a[4+i] ^ b[4+i] ^ 1'b1;
                assign c_upper_1[i] = (a[4+i] & b[4+i]) | (a[4+i] ^ b[4+i]) & 1'b1;
            end else begin
                assign sum_upper_1[i] = a[4+i] ^ b[4+i] ^ c_upper_1[i-1];
                assign c_upper_1[i] = (a[4+i] & b[4+i]) | (a[4+i] ^ b[4+i]) & c_upper_1[i-1];
            end
        end
    endgenerate

    // Select sum and carry for upper block based on carry-out from lower block
    wire c_select;
    assign c_select = c_lower[3];

    assign cout = c_select ? c_upper_1[3] : c_upper_0[3];

    genvar j;
    generate
        for (j = 0; j < 4; j = j + 1) begin : gen_upper_mux
            assign sum[4+j] = c_select ? sum_upper_1[j] : sum_upper_0[j];
        end
    endgenerate

    assign sum[3:0] = sum_lower;

endmodule
