# Stream arbiter, four 8-bit inputs

Optimization target: `src/cc_stream_arbiter.sv`. The fixed elaboration is `stream_arbiter_4x8`, which instantiates `cc_stream_arbiter` with `data_t=logic [7:0]`, `NumInp=4`, and `ArbMode=cc_pkg::ARB_RR`.

Preserve module interfaces, parameter contracts, exact clock-cycle behavior, active-low asynchronous reset, synchronous clear, ready/valid transfers, data selection, round-robin fairness and lock-in behavior under backpressure. A valid output payload remains stable until accepted. Frozen dependencies, wrapper and oracle are not optimization targets. The original implementation and formal comparison of the whole elaborated top define the equivalence obligation; the independent finite oracle checks balanced service, stalls, and single requests. Do not infer a workload energy metric from estimated physical power.
