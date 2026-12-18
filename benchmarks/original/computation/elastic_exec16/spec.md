# D15 — Two-stage elastic execution unit
A single-clock, 16-bit unsigned execution pipeline with two independently stallable
registered stages. Initial benchmark configuration: 16 bits.

Inputs: clk, rst (synchronous active-high), in_valid, op[1:0], a[15:0], b[15:0], out_ready.
Outputs: in_ready, out_valid, result[31:0].
Operations: 0 = zero-extended addition (17 meaningful bits), 1 = unsigned 32-bit
product, 2 = zero-extended bitwise XOR, 3 = zero-extended unsigned minimum.

A transaction is accepted at a rising edge when in_valid && in_ready and rst=0.
It retires at a rising edge when out_valid && out_ready and rst=0. Preserve FIFO
order, exact cycle-level handshake and outputs, with no loss or duplication.
Stage 1 holds operands/op; stage 2 holds the computed result. The second stage
can advance when empty or when the sink is ready; the first stage can accept
when empty or when it advances. With no stalls, a transaction accepted at edge N
becomes visible after edge N+1; steady-state throughput is one per cycle.
Output data must remain stable under backpressure; result is zero when out_valid=0.
Reset discards all pending transactions and clears both valid bits at the edge.
Inputs are held while valid and not ready, except across reset. Reset edges do
not count as transfers. No clock gating or CDC. Benchmark equivalence initially
requires cycle-accurate behavior; latency-changing optimization is a later track.
