# SECDED 8-bit encoder and decoder

Combinational extended Hamming code (13,8).
Parity positions are 1, 2, 4 and 8.
Data positions are 3, 5, 6, 7, 9, 10, 11 and 12.
Bit 13 is overall even parity.

Requirements:
- Encode every 8-bit input correctly.
- Decode an unchanged codeword without error flags.
- Correct every single-bit error, including parity errors.
- Detect every double-bit error without reporting correction.
- On an uncorrectable error, expose uncorrected data.
- No state, clocks or pipeline latency.
- Preserve the reference interface and output behavior.

Three or more bit errors are outside the guaranteed
SECDED correction/detection contract.
