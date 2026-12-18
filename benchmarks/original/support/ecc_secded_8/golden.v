module ecc_secded_8(
    input wire [7:0] data_in,
    input wire [12:0] code_in,
    output reg [12:0] code_out,
    output reg [7:0] data_out,
    output reg corrected,
    output reg uncorrectable
);
    reg [12:1] enc, dec;
    reg [3:0] syndrome;
    integer i;

    always @* begin
        enc = 0;
        {enc[12], enc[11], enc[10], enc[9],
         enc[7], enc[6], enc[5], enc[3]} = data_in;

        enc[1] = enc[3] ^ enc[5] ^ enc[7] ^
                 enc[9] ^ enc[11];
        enc[2] = enc[3] ^ enc[6] ^ enc[7] ^
                 enc[10] ^ enc[11];
        enc[4] = enc[5] ^ enc[6] ^ enc[7] ^ enc[12];
        enc[8] = enc[9] ^ enc[10] ^ enc[11] ^ enc[12];

        code_out = {^enc, enc};
    end

    always @* begin
        dec = code_in[11:0];
        syndrome = 0;
        corrected = 0;
        uncorrectable = 0;

        for (i=1; i<=12; i=i+1)
            if (dec[i])
                syndrome = syndrome ^ i[3:0];

        if (^code_in) begin
            if (syndrome == 0)
                corrected = 1;
            else if (syndrome <= 12) begin
                dec[syndrome] = ~dec[syndrome];
                corrected = 1;
            end else
                uncorrectable = 1;
        end else if (syndrome != 0)
            uncorrectable = 1;

        data_out = {dec[12], dec[11], dec[10],
                    dec[9], dec[7], dec[6],
                    dec[5], dec[3]};
    end
endmodule
