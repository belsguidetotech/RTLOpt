`timescale 1ns/1ps
module ecc_secded_8_tb;
    reg [7:0] data_in;
    reg [12:0] code_in;
    wire [12:0] code_out;
    wire [7:0] data_out;
    wire corrected, uncorrectable;
    reg [12:0] original;
    integer d, i, j, p, k, checks;
    reg parity;

    ecc_secded_8 dut(
        data_in, code_in, code_out, data_out,
        corrected, uncorrectable
    );

    initial begin
        checks = 0;
        code_in = 0;

        for (d=0; d<256; d=d+1) begin
            data_in = d;
            #1;
            original = code_out;

            if ((^original) !== 1'b0)
                $fatal(1, "Overall parity failed");

            for (p=1; p<=8; p=p*2) begin
                parity = 0;
                for (k=1; k<=12; k=k+1)
                    if ((k & p) != 0)
                        parity = parity ^ original[k-1];
                if (parity !== 1'b0)
                    $fatal(1, "Hamming parity failed");
            end

            if ({original[11:8], original[6:4],
                 original[2]} !== data_in)
                $fatal(1, "Encoding data mismatch");

            code_in = original;
            #1;
            if ({uncorrectable, corrected, data_out}
                !== {2'b00, data_in})
                $fatal(1, "Clean decode failed");
            checks = checks + 1;

            for (i=0; i<13; i=i+1) begin
                code_in = original ^ (13'd1 << i);
                #1;
                if ({uncorrectable, corrected, data_out}
                    !== {2'b01, data_in})
                    $fatal(1, "Single-bit correction failed");
                checks = checks + 1;
            end

            for (i=0; i<13; i=i+1)
                for (j=i+1; j<13; j=j+1) begin
                    code_in = original ^
                              (13'd1 << i) ^
                              (13'd1 << j);
                    #1;
                    if ({uncorrectable, corrected}
                        !== 2'b10)
                        $fatal(1, "Double error detection failed");
                    if (data_out !==
                        {code_in[11:8], code_in[6:4],
                         code_in[2]})
                        $fatal(1, "Uncorrected data mismatch");
                    checks = checks + 1;
                end
        end

        $display("Checks: %0d", checks);
        $display("RTLRECIPE_ECC_PASS");
        $finish;
    end
endmodule
