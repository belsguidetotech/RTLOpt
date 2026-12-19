# F09 CDC32 physical qualification (identity control)

This deliberately narrow multi_clock profile qualifies the existing paired worker for the frozen PULP two-phase CDC. It does not authorize autonomous multi-clock RTL optimization, arbitrary clock-domain designs, metastability safety claims, or warm-reset behavior.

- Source and destination clocks: 30 ns and 70 ns. Provisional die 200 x 200 um, core 190 x 190 um, identical physical inputs for both sides.
- Asynchronous crossing maximum-delay constraints in both directions use the shorter period, ignoring launch and capture clock latency. Only cross-domain hold checks are excluded; reset paths are excluded under the documented POR assumptions. No blanket asynchronous clock grouping or setup false paths.
- Live post-RCX OpenSTA queries require exactly 35 source and 36 destination mapped register data pins, two clocks, intra-domain setup/hold, both directional worst max-delay checks, and distinct timed physical paths through the original request, acknowledgement and all 32 payload bits. Missing named nets, missing timing paths, unexpected endpoint aliasing or mismatched SDC fail closed. The path checks are not a proof of bit-for-bit mapping under arbitrary optimization or metastability safety.
- Paired comparison still requires ordinary compile/simulation/EQY/generic synthesis, verified Verilog export, final implementation equivalence, nonnegative timing, DRC, antenna checks, and actual extracted SPEF. It reports no global Fmax.
- Only byte-identical editable RTL is admitted. `agents.run_campaign run` still blocks multi-clock campaigns, and identity-control results cannot enter worker optimization selection. This restriction must remain until multi-clock proof semantics, CDC structure preservation under changes, mapped endpoint semantics and negative controls have been independently validated.
- The existing workflow emits a compact results-only receipt. Raw timing records remain on the worker, as with the existing evidence policy; there is no artifact upload or independent raw-evidence replay.

## Tests

`python -m pytest tests/test_cdc_physical.py tests/test_f09_integration.py -vv` exercises deterministic synthetic report/constraint/identity contracts, mock Tcl queries, and existing profile compatibility. Actual mapped names, SDC serialization, OpenSTA API and physical timing behavior require the pinned hosted worker. Do not weaken missing-path checks to obtain a passing run.
