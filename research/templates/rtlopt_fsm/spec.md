# RTL-OPT FSM experimental specification

Source: https://github.com/hkust-zhiyao/RTL-OPT ; original benchmark pinned to
`25e4bbe052f02fde7f34eb8c3e37a7656e7dce20`.

* Top `fsm`; inputs: `clk`, asynchronous active-low reset `rst_n`, `start`,
  `data_in[7:0]`; outputs: `data_out[7:0]`, `done`.
* Correctness authority: observable sequential equivalence to the copied upstream
  suboptimal baseline under the recorded EQY configuration. The directed
  self-checking testbench provides supplemental, non-exhaustive simulation evidence.
* Baseline is NOT the expert implementation; the normalized expert is a separate
  positive-control candidate, not an LLM-generated optimization.
* Timing: 10 ns clock with 1 ns IO delays and default-activity estimated power;
  no workload-annotated energy measurements.
* Acceptance: all compile, simulation, formal, synthesis and paired PPA gates pass;
  no unproved candidate may be scored as an optimized design.
