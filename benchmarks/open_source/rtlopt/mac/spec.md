# RTL-OPT signed pipelined MAC: frozen functional specification

Source: https://github.com/hkust-zhiyao/RTL-OPT/tree/25e4bbe052f02fde7f34eb8c3e37a7656e7dce20/benchmark/mac
License: upstream MIT (see upstream_LICENSE.txt). The original `mac.v` bytes are unmodified.

Top module `mac` has an unsigned clock `clk`, synchronous high-active `reset`,
signed 8-bit inputs `a` and `b`, and signed 16-bit registered output `z`.

On every rising clock edge, the reference performs these simultaneous updates:

- `a_reg <= a`, `b_reg <= b`.
- `product_reg <= signed(a_reg * b_reg)` truncated to 16 bits.
- When `reset` is asserted, `acc <= 0`. Otherwise `acc <= acc + product_reg`, wrapping at 16 bits.
- `z <= acc` (the *previous* accumulated value, not the just-computed sum).

Thus the input, product, accumulation, and output contain separate pipeline
stages. Preserve exact cycle-by-cycle outputs, reset behavior, signed arithmetic,
wraparound, all ports and widths. Valid optimizations may restructure arithmetic
and its mapped implementation, but cannot remove latency or alter behavior.

Verification: independently written self-checking testbench (directed and
reproducible pseudo-random vectors) plus golden-versus-candidate formal
proof. The testbench is supplementary, not exhaustive.

**Important:** Upstream `benchmark/mac_ref/mac_ref.v` removes pipeline stages.
It is not a valid equivalent candidate under this cycle-accurate contract;
do not use it as a proof-positive example. A separate RTL-OPT `mac_ref` result
must not be conflated with formally equivalent RTLRecipe improvements.

Research physical setup: pinned SKY130HD ORFS flow, 20 ns clock, fixed
S/D input/output delays, a default-activity estimated-power methodology.
Never report estimated power as measured energy. Do not claim an improved PPA
implementation unless local verification and the complete paired physical
comparison both pass and the deterministic selector returns IMPROVEMENT.
