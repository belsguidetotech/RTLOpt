# OpenTitan SECDED 39/32 encoder

Encode a 32-bit payload into a systematic 39-bit codeword.
The original OpenTitan decoder must recover the payload
for every single-bit corruption of a valid codeword and
detect every double-bit corruption.

The golden RTL is unchanged upstream code.
The local testbench is AI-assisted evaluation material
and requires independent review before benchmark release.
