# Frozen RTL-OPT 64-bit combinational ALU specification

Source (MIT license): https://github.com/hkust-zhiyao/RTL-OPT/blob/25e4bbe052f02fde7f34eb8c3e37a7656e7dce20/benchmark/alu_64bit/alu_64bit.v
Original source RTL is preserved verbatim; a copy of the upstream license is in `upstream_LICENSE.txt`.

Top module: `alu_64bit`. Inputs: 64-bit unsigned bit-vectors `a` and `b`, and 3-bit `Oper`. Output: `sum`, a 64-bit bit-vector.

The circuit is **purely combinational**: no clock, latency, registered state, or input history. Preserve the exact module name, port names, port directions, widths, and bit-vector behavior.

| Oper | sum |
|---|---|
| `3'b000` | `a + b`, modulo 2^64 |
| `3'b001` | `a - b`, modulo 2^64 |
| `3'b010` | `b - a`, modulo 2^64 |
| `3'b011` | `a | b` |
| `3'b100` | `a & b` |
| `3'b101` | `a ^ b` |
| `3'b110` | `~(a ^ b)`, 64-bit bitwise XNOR |
| `3'b111` | `64'b0` |

The original RTL has an internal `c_out` signal; it is not a module output and is not an optimization objective. The correctness contract is the observable 64-bit `sum` for **every** combination of operands and operation. Never change the interface or weaken the formal equivalence check. Four-state simulation corner cases are diagnostic, but functional EQY equivalence on two-state bit-vector semantics is the formal correctness gate.

Validation uses a separately authored deterministic directed/random self-checking testbench plus golden-versus-candidate EQY equivalence and Yosys synthesis. Upstream `alu_64bit_ref` is not included in Designer inputs; reserve expert solutions for held-out comparison.

The optional physical configuration uses a virtual 40 ns I/O timing clock because this design has **no real clock port**. The current RTLOpt ORFS physical workflow was validated on clocked designs; it may require separate support for clockless designs, CTS, hold metrics, Fmax, and final reporting. Do not claim PPA completeness or improvement until the full pinned paired flow produces validated and comparable measurements. The virtual-clock period is an experimental timing budget, not a design clock.
