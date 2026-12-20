# Held designs: qualification review, December 20, 2026

This is a preparation checklist, not an admission override. All seven designs
passed native compilation, original simulation and synthesis. The three failed
hosted identities have no routed measurements. Leave the original source lock,
RTL, specification, native testbench, and all prior receipts unchanged.

## 1. F16 formal scalability (three identities)

| Design | Existing evidence | Next step |
|---|---|---|
| RTLLM div_16bit | Run 50553535522; compilation/simulation PASS; 300 s formal TIMEOUT | Inspect independent elaborated JSON and EQY partitions; distinguish nonlinear divider proof cost from setup cost |
| Secworks AES | Run 50556692980; compilation/simulation PASS; formal TIMEOUT | Preserve all fixed bundle dependencies; inspect full external-output coverage and expensive partition(s) |
| Secworks SHA-256 | Run 50556692994; compilation/simulation PASS; formal ERROR | Inspect actual Slang elaboration/interface/EQY log; do not attribute to solver complexity before seeing it |

Use the read-only diagnostic command in an existing checkout having this
review code and the exact frozen source lock, **after** running campaigns finish
if switching branches would change the running checkout:

```sh
export PATH="$HOME/opt/oss-cad-suite/bin:$PATH"
BASE="$HOME/Desktop/skillbuilder/0ml/computing"
DATASET="$BASE/RTLOpt-dataset-expansion"
DIAG="$DATASET/experiments/blocked-review-$(date -u +%Y%m%dT%H%M%SZ)"
python -m scripts.benchmark.review_blocked --out "$DIAG" --timeout 300
```

Use repeatable `--design secworks_sha256` (and a new output directory) for a
targeted diagnosis. The command runs existing verification gates for the three
failed identities, captures raw formal status and exact diagnostic logs, and
compares independently elaborated JSON where interface validation succeeded.
For the four held scenarios it validates the unchanged source lock and writes
a physical review receipt only; it does not dispatch them.

Exact structural equality is a *diagnostic*, not PASS. Canonicalization removes
only Yosys source locations (attributes named `src`); cell types, connectivity,
parameters, state/init, bit IDs, widths, ports and other attributes remain.
Opaque modules and special formal cells are rejected. No EQY marker is written,
and the existing gate remains the source of truth.

F16 proposed implementation sequence:

1. Distinguish actual mismatch/trace, solver unknown, timeout, frontend error,
   invalid interface, and tool unavailability. Keep original diagnostics.
2. For byte-identical source bundles, investigate a separately reviewed
   independently elaborated structural-identity certificate. Require identical
   complete source/dependency inputs, successful elaboration and interface
   validation, no opaque/unresolved behavior, exact full structural relation and
   all outputs/state accounted for. Test negative controls (init/reset, changed
   output, changed dependency, parameter, nondeterminism). Do **not** accept
   a source-file hash alone or the diagnostic script as a proof.
3. For changed RTL, try an EQY SAT + ABC PDR portfolio (as in the serial-to-
   parallel supplemental proof), audited full output bit coverage, without
   unjustified internal match/cutpoint assumptions; keep one total budget,
   strategy receipts and actual proof marker. Never override a demonstrated
   counterexample, bypass a timeout, or use deeper bounded simulation as proof.
4. Test on pinned local and hosted OSS CAD, then route the three exact identity
   candidates on the reviewed new commit using new receipt directories. Only
   an admitted formal proof + synthesis + actual paired routed report can
   qualify them. Nonidentity autonomous candidates must satisfy the same gate.

Do not rerun all historical campaigns after F16 automatically. Reevaluate exact
blocked candidates as a separately labeled recovery cohort; a new optimization
campaign is a separate arm with the original attempt budget and seed policy.

## 2. Four physical-contract holds: RTL and original specification review

| Design | Observed RTL | Proposed constraint/qualification | Still required |
|---|---|---|---|
| freq_div | Positive-edge source CLK_in; asynchronous active-high RST. CLK_50, CLK_10, CLK_1 toggle every 1, 5, 50 source cycles respectively | 10 ns primary clock follows spec (100 MHz); steady-state generated outputs divide by 2, 10, 100. Model explicit outputs, reset protocol and output load; audit generated clock objects, waveform, setup/hold and path coverage | OpenSTA generated-clock semantics at output ports and reset phase; actual routed STA |
| freq_divbyfrac | Default MUL2_DIV_CLK=7, posedge counter, posedge/negedge pulse registers, OR output; original spec 3.5× and 3/4 half-cycle duty portions | Source clock 50% waveform and half-cycle timing; default parameter only; use explicit edge/phase model **after** reset-relative waveform is reviewed; never round 3.5 to 3 or 4 | Both edge domains, high/low intervals, pulse integrity and actual STA; original TB samples every half-cycle, not continuous glitch signoff |
| freq_divbyodd | Default NUM_DIV=5, distinct posedge/negedge counters and registered components ORed; active-low reset initializes both components high | Source clock 50% waveform and half-cycle timing; characterize generated 5× output with observed phase and duty; explicit edge model only after waveform review | Default-parameter scenario, reset release/phase, min high/low pulse and actual STA |
| square_wave | Input freq controls interval dynamically; initial count=0 and wave_out=0; **no reset port** | Keep a characterization-only profile distinct from usable ASIC generated clocks; no fixed output period for variable freq, no ASIC initial-state guarantee | Review whether characterization only is acceptable. No reset addition or assumption; keep excluded from signoff/optimization cohort until approved |

For the first design, the following is an **illustrative draft fragment**, not
a final SDC or a physical measurement. Do not insert it into the existing
lock or dispatch it:

```tcl
create_clock -name CLK_in -period 10.0 -waveform {0 5} [get_ports CLK_in]
create_generated_clock -name CLK_50 -source [get_ports CLK_in] -divide_by 2 [get_ports CLK_50]
create_generated_clock -name CLK_10 -source [get_ports CLK_in] -divide_by 10 [get_ports CLK_10]
create_generated_clock -name CLK_1 -source [get_ports CLK_in] -divide_by 100 [get_ports CLK_1]
```

A research-generated SDC is always separate from upstream verification data.
The existing profile validator intentionally rejects generated clocks. Add a
distinct profile only after reviewing exact semantic and tool contracts:
master/derived clock inventory, duty/phase/edge propagation, exact constraints
on reset, data and output loading, routed timing metrics with named endpoints,
no missing or unconstrained relevant paths, and explicit clock/pulse coverage.
Do not reuse F09's asynchronous CDC profile for clocks related to a common
source; do not blanket-false-path a generated output. Dynamic square-wave
frequency and initialization are a different contract, not an integer divider.

Admission sequence: reviewed constraints/scenario + toolchain pin (separate
versioned scenario, not a rewritten original lock) -> original simulation and
formal identity -> synthesis -> actual post-route STA/physical qualification ->
new locked scenario receipt -> autonomous attempts. Keep results local.
