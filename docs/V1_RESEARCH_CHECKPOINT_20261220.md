# RTLRecipe / RTLBench V1 research checkpoint — 2026-12-20

**Status: preliminary evidence reconciliation; not a final experimental report or a change to the runtime.** Preserve all original RTL, upstream specifications/oracles, source-lock hashes, physical scenarios and historical receipts. Do not upload PPA artifacts.

## Admission funnel

The main-branch `datasets/rtlrecipe_v1/source-lock.json` contains 49 registered designs: 5 existing pilots, 33 eligible for identity attempts, 4 physical-contract holds, and 7 native baseline failures. This means 42 native passes, not 49. Prior reported five pilot identity passes plus 14 hosted L1 successes and 14 hosted L2 successes give a target of 33 identity-qualified designs (local receipt validation still required). The five remaining attempted identities failed recovery. Identity calibration is not autonomous optimization.

```mermaid
flowchart TD
 A[49 registered original designs] --> B[42 native baseline passes]
 A --> C[7 native baseline failures]
 B --> D[38 identity-attempt or pilot designs]
 B --> E[4 physical-contract holds]
 D --> F[33 reported or hosted identity passes]
 D --> G[5 failed identities]
 F --> H[Reconcile completed autonomous campaign receipts]
 H --> I[Deterministic grading and controlled ablation]
```

## Latest identity recovery

Hosted runs inspected on runtime revision `6eedb92d97c23bf17b59750676a16acfecf45c58`; all five concluded failure.

| Design | Hosted run | Compilation / simulation | Formal | Remaining blocker |
|---|---:|---|---|---|
| div_16bit | [50670069430](https://github.com/belsguidetotech/RTLOpt/actions/runs/50670069430) | PASS / PASS | TIMEOUT | 300 s budget |
| alu | [50670069429](https://github.com/belsguidetotech/RTLOpt/actions/runs/50670069429) | PASS / PASS | ERROR | Inspect actual formal frontend and EQY diagnostic; error is not inequivalence |
| multi_booth_8bit | [50670218216](https://github.com/belsguidetotech/RTLOpt/actions/runs/50670218216) | PASS / PASS | PASS | Generic synthesis PASS; ORFS baseline synthesis fails check -assert with sixteen unmapped `$_ALDFFE_PPN_` cells |
| secworks_aes | [50670550177](https://github.com/belsguidetotech/RTLOpt/actions/runs/50670550177) | PASS / PASS | TIMEOUT | Formal scalability |
| secworks_sha256 | [50670710124](https://github.com/belsguidetotech/RTLOpt/actions/runs/50670710124) | PASS / PASS | ERROR | Inspect frontend/partition diagnostic |

No routed measurements from these failed identities. Do not redispatch unchanged jobs as if they represent independent optimization experiments. Use new versioned diagnostic/recovery cohorts and require the same correctness gates. See [blocked review](BLOCKED_DESIGNS.md).

Four physical holds: freq_div, freq_divbyfrac, freq_divbyodd, square_wave. Generated-clock phase/duty and initialization require independently reviewed constraints and real STA. Do not adapt asynchronous CDC constraints to waive related-clock timing.

Native failed designs (original registry):

| Design | Compile | Simulation | Synthesis |
|---|---|---|---|
| ring_counter | PASS | FAIL | PASS |
| clkgenerator | PASS | FAIL | PASS |
| freq_divbyeven | PASS | FAIL | PASS |
| float_multi | PASS | PASS | FAIL |
| radix2_div | PASS | FAIL | PASS |
| synchronizer | PASS | PASS | FAIL |
| secworks_uart | PASS | FAIL | PASS |

### Successful L2 hosted identity calibrations

These jobs succeeded on the expansion revision, but local report validation and completed candidate campaigns are separate obligations.

| Design ID | Run |
|---|---:|
| rtllm_v21_accu | [50642683689](https://github.com/belsguidetotech/RTLOpt/actions/runs/50642683689) |
| rtllm_v21_calendar | [50649594532](https://github.com/belsguidetotech/RTLOpt/actions/runs/50649594532) |
| rtllm_v21_fsm | [50649196667](https://github.com/belsguidetotech/RTLOpt/actions/runs/50649196667) |
| rtllm_v21_instr_reg | [50648816134](https://github.com/belsguidetotech/RTLOpt/actions/runs/50648816134) |
| rtllm_v21_lifobuffer | [50648299623](https://github.com/belsguidetotech/RTLOpt/actions/runs/50648299623) |
| rtllm_v21_multi_16bit | [50642683631](https://github.com/belsguidetotech/RTLOpt/actions/runs/50642683631) |
| rtllm_v21_parallel2serial | [50649195278](https://github.com/belsguidetotech/RTLOpt/actions/runs/50649195278) |
| rtllm_v21_pe | [50642683694](https://github.com/belsguidetotech/RTLOpt/actions/runs/50642683694) |
| rtllm_v21_ram | [50648299635](https://github.com/belsguidetotech/RTLOpt/actions/runs/50648299635) |
| rtllm_v21_rom | [50648788345](https://github.com/belsguidetotech/RTLOpt/actions/runs/50648788345) |
| rtllm_v21_sequence_detector | [50649624465](https://github.com/belsguidetotech/RTLOpt/actions/runs/50649624465) |
| rtllm_v21_signal_generator | [50650045518](https://github.com/belsguidetotech/RTLOpt/actions/runs/50650045518) |
| rtllm_v21_traffic_light | [50649196649](https://github.com/belsguidetotech/RTLOpt/actions/runs/50649196649) |
| rtllm_v21_width_8to16 | [50649221534](https://github.com/belsguidetotech/RTLOpt/actions/runs/50649221534) |

The earlier L1 identity cohort on revision `4a68c8e5a454cc318f98ca21c5374ac0f8dcadf5` had 14 successful hosted jobs and one failed divider job. Source-lock membership and local qualification receipts must be reconciled before claiming a full cohort.

## Benchmark and grading

PR [#58](https://github.com/belsguidetotech/RTLOpt/pull/58) merged the deterministic receipt grader into main. PR [#59](https://github.com/belsguidetotech/RTLOpt/pull/59) merged into the #58 feature branch, *after* #58 merged to main; the supplemental measurements revision can be used in the existing separate measurements checkout but is not yet integrated into main at this checkpoint. The revised [rubric](BENCHMARK_RUBRIC.md) is a proposal, not retrospective grades. Use the exact historical campaign checkout for original evidence and the existing measurement checkout for evaluation code.

Prior reported 19 audited campaigns are exploratory evidence, not a complete current cohort. No local final grades, additional campaign completions or actual native assertion/energy evidence were retrieved during this GitHub audit. Reconcile all complete result.json files; grade their exact cohort roots using the documented command, separate rejected receipts and incomplete attempts. Retain T05 partial/missing and T12 NOT_MEASURED where warranted. Keep raw local results; share only audited aggregate summaries, no private paths, prompts, secrets or PPA artifacts.

Publish separate denominators: screened designs, native-qualified designs, identity-qualified designs, completed autonomous campaigns, actual proposed/evaluated candidates, simulation passes, full formal proofs, routed comparisons, worker-verified Pareto improvements and independently replayed improvements. Record tradeoffs, regressions, no gain, tool errors, timeouts, skipped/duplicates and missing metrics. Do not present compilation success as whole-design correctness.

## Controlled study before V1 closeout

Freeze F01–F15 runtime SHA, original data and scenario pins, model/provider, seed list, attempts (3), and resource budgets. Historical pilot and expansion commits differ; label cohorts explicitly. Use a predeclared representative subset drawn from the qualified designs and paired repetitions:

- A: independent one-shot Designer samples with identical prompts and no iterative feedback (three samples; pass@k if independent).
- B: iterative Designer with deterministic evaluator feedback; no LLM Learner reflection.
- C: full Designer–Learner–Evaluator–Orchestrator pipeline with the same gates and three attempts.
- Optional later D: full pipeline without experience injection, with all other settings matched.

Compare full-proof rate, routed eligibility, verified improvement rate, area/timing/estimated power deltas, cost, time, tokens and failure recovery transitions. Do not disable mandatory verification in any scored arm. No-feedback mode is advertised in the existing runner, but its main execution path requires auto feedback and fixed budget: it is not currently a validated ablation switch. Explicit isolated ablation arms and regression tests are needed. Pre-register subset, budgets, metrics and paired analysis; use several seeds where feasible and report confidence intervals/limitations. No tuning on the held-out evaluation set.

## V1 research contribution and paper

Candidate thesis: evidence-preserving, correctness-gated autonomous RTL optimization and cross-design analysis of where proposals and verification/physical qualification fail. The work does not yet establish state-of-the-art PPA improvement, causal benefit of the Learner, industrial physical signoff, all-14 measurements, or all-five-level coverage. Related work already includes RTL-OPT (https://arxiv.org/abs/2601.01765), CVDP (https://arxiv.org/abs/2506.14074), RTLScout (https://arxiv.org/abs/2606.06530) and ARES (https://arxiv.org/abs/2607.27879). Distinguish our contribution by reproducible evidence, original oracle provenance, hard formal/physical gates, trajectory analysis and controls, not simply using agents or EDA.

Deliver: frozen dataset manifest/licenses and admission table; reproducible tool configurations and result schema; cohort-level graded summaries; stage attrition chart, level/domain matrix, PPA Pareto plots for comparable measured pairs, trajectory/failure taxonomy, ablation figures; paper draft and limitations. Study the optimization space empirically (edit type, correctness preservation, cost and feasible PPA), then prioritize formal scalability/repair and physical scenario support in V2. Keep candidate improvement experiments on new versioned cohorts; use current data as development evidence, not an undisclosed tuning set.

V2 research roadmap: (1) structural identity and partitioned EQY/PDR portfolio, verified counterexamples and recovery; (2) correctness-conditioned design-space search and matrix representation, curated skills and trajectory-based learning with explicit rewards/costs; (3) generated-clock and mapped-cell qualification; (4) model/workflow runner interfaces and independent leaderboard; (5) validated physical power/energy estimation then hardware/FPGA correlation, commercial-tool replication if authorized, and digital-twin research; (6) contract and architecture abstractions extending beyond RTL. Keep each hypothesis testable in isolation.
