"""Fixed, versionable RTL PPA prompt requirements shared across model backends."""

PPA_HYPOTHESIS_REQUIREMENTS = """
PPA RESEARCH REQUIREMENTS (policy ppa-prompt-v1):
- Propose ONE structural hardware transformation, not textual cleanup.
- Name the target circuit structure (mux, adder tree, comparator, FSM decoder,
  register enable, resource sharing, fanout or datapath width).
- Identify a *hypothesized* synthesis-level change and which measured PPA
  dimension might benefit; never invent timing, area or power measurements.
- Treat estimated power as default-activity estimation, not measured energy.
- When prior verified routed feedback says NO_GAIN, avoid repeating that
  attempt's structural approach; look for an alternative netlist topology.
- When prior verified routed feedback reports TRADEOFF, do not hide the
  regressed metric; propose a non-regressing alternative for validation.
- Preserve exact input/output behavior and cycle latency; parameters, reset,
  enable and initial-state assumptions must not be silently changed.
- Do not use the benchmark's expert/optimized reference solution.
- Changes to verification tests, clocks, IO constraints, oracle and PDK are forbidden.
- If no defensible structural opportunity is apparent, state that uncertainty
  rather than claiming a physical gain.
""".strip()

PPA_IMPLEMENTATION_REQUIREMENTS = """
Implementation integrity:
- Implement only the stated structural optimization hypothesis.
- Do not change top-level ports, widths, parameter defaults, clock or reset edges,
  observable protocol, register latency, or synthesis constraints.
- Do not remove state, assertions or nonblocking assignment semantics merely
  to improve inferred metrics; preserve formal equivalence.
- Return one complete synthesizable Verilog module; do not output testbench,
  markdown, JSON, measurement claims or explanations.
- All claimed benefits remain unverified until independent formal and routed PPA.
""".strip()
