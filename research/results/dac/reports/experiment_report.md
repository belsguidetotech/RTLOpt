# RTLRecipe DAC experimental evidence report

This bundle separates newly preregistered optimization trials, executed synthetic
recovery tests, executed local RTL mutation checks, and unexecuted work.
Architecture diagrams and generated plots do not establish experimental completion.

## Evidence status

- Newly planned independent pilot trials: **3**.
- Audited completed independent optimization trials: **0**.
- Recorded synthetic recovery case/strategy rows: **66**.
- Recorded verification check rows: **14**.
- Historical pilot observations included in new-trial statistics: **0**.
- Optimization significance tests: **not performed**.

See `../summaries/statistical_summary.json` for null-valued unavailable outcomes,
trial group sizes and verification statuses. Each table and figure is derived from
hash-listed source evidence in `../manifests/report_inputs.json`.

## Experiments A and D: optimization and generalization

The Counter12 pilot preregisters three arms, one requested independent seed per
arm, and two candidate attempts per trial. The single-shot arm receives no
feedback on either attempt; local feedback is restricted to independently verified
pre-layout evidence; only the physical arm may receive validated routed feedback.
All arms receive equal attempt and physical-scoring allocations.

No audited newly completed optimization trial is currently available in this
bundle. Success@K, acceptance rates, PPA deltas, Pareto outcomes, measured inference
cost, confidence intervals and paired optimization comparisons are unavailable.
They must not be read as zero-valued experimental results. Figure 2 marks this
missingness explicitly. Figure 4 records the absence of new per-design routed
trajectories. Counter12, MAC, ALU64 and FSM configurations are listed separately in
Table 1; their absolute PPA metrics are never pooled.

The pilot ceiling is 18 model calls,
144000 allocated total tokens (including a
98304 output-token ceiling), and
6 paired physical runs (up to
12 baseline and candidate implementations). Estimated monetary cost is unavailable until
pricing and runner quota are confirmed. The exact preregistered model is
`cohere/north-mini-code:free`, pinned to the configured provider; it is not silently
substituted. Hosted seed requests do not guarantee deterministic inference.
The operator explicitly selected **offline-only execution** for this run.
No credential access, live model calls or remote PPA dispatch was authorized or performed.
Live inference and remote physical execution remain unexecuted.

## Experiment B: stateful recovery

Table 3 contains only executed deterministic synthetic fault-injection rows.
The strategy comparison exercises state/evidence recovery with local software
operations; duplicated EDA work and wasted model calls are explicitly synthetic
operation counts, not measurements of real synthesis, routing, or paid inference.
Wall time is measured on the executing host and depends on filesystem/cache state.
A safely blocked missing/tampered/ambiguous outcome is not silently labeled a
completed task. Figure 3 visualizes measured local recovery latency per strategy.
These paired injected scenarios are not independent optimization trials and do
not support claims about industrial EDA recovery speedups.

## Experiment C: holistic verification

Table 4 preserves applicability and the exact PASS, FAIL, NOT_RUN,
UNAVAILABLE and NOT_APPLICABLE status vocabulary.
Mutation and candidate checks use the existing verification adapters, rather than
changing reference behavior to make mutants pass. An unavailable or unexecuted
formal check is never a proof. The operator-supplied eight-family/fourteen-check protocol is versioned in
`research/protocols/rtlrecipe_8families_14checks.yaml`. Table 4 follows that exact
inventory; unsupported checks are explicitly unavailable or not run. The per-check
`check_claim_to_evidence.csv` lists all fourteen checks and observed support.
`observed_execution_wall_seconds` includes inference and orchestration; it is not
labeled as EDA-only runtime. Detection and false
acceptance must be interpreted only for checks actually executed and cases with
known mutant labels. Unavailable physical/formal measurements remain unavailable.

## Statistics and limitations

The statistical unit for A/D is an independent preregistered trial; candidates,
replayed physical artifacts, and historical pilots cannot inflate sample size.
Blocked/unexecuted trials are reported separately from executed failures. With no
completed live pilot trials, there is no support for success-rate or significance
claims. Future descriptive Wilson intervals are available only for audited
terminal trial outcomes; paired comparisons require matched completed seeds.
No significance test has been performed.

Additional source limitations:

Executed mutation findings: 6 known faulty cases; 1 false acceptance(s) by weaker screening; 5 detected faults. Weak checks took 1.025512 s and additional checks took 2.1968799999999997 s. Complete-gate false acceptance remains unavailable when required formal/physical checks did not execute. These are deterministic case outcomes, not trial success rates.

- Synthetic model/verifier/transport/publication/replay/learner callbacks; no actual RTL verification or PPA
- Measured elapsed durations cover local Python/filesystem recovery, not EDA or remote latency
- Stateful partial verification folders remain blocked to prevent overwriting incomplete evidence
- Correctness failures are safe terminal rejections; completion does not mean an optimized candidate
- Stateless baseline starts a fresh local workspace; old evidence remains preserved for the audit
- No model token usage or monetary cost is measured or imputed
- Authoritative taxonomy supplied by operator; unavailable implementations remain explicitly unavailable
- Deterministic injected faults are not independent optimization trials
- Local simulation false acceptance is measured against known injected fault labels
- No claim that unavailable formal, assertion coverage, DRC or physical checks detected a fault
- C13 measures bounded local runtime only; memory/GPU/cost utilization not measured

See `incomplete_experiments.md`, `claim_to_evidence.csv`, and `reproduction_runbook.md`.
