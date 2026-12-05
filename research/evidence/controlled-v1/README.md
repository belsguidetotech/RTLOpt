# RTLRecipe V1 — controlled experimental evidence

Completed December 4, 2026 (Chicago time). This is a console-log-derived analytical snapshot, not a replacement for the original hash-bound experiment directories. Runtime: [b62b531](https://github.com/belsguidetotech/RTLOpt/commit/b62b5312b894b4ed965322b48df9bc191fb31c60). No model calls or EDA execution were performed to produce this snapshot.

## Cohort

| Cohort | Campaigns | Attempt reservations |
|---|---:|---:|
| Independent four-design budget-3 pilot | 16 | 48 |
| Independent four-design budget-10 pilot | 16 | 160 |
| Eight-design budget-10 expansion, including replacement retries | 32 | 320 |
| **Total completed** | **64** | **528** |
| Original interrupted crossbar campaigns, excluded | 2 | 13 |

12 unique RTL designs, 348 evaluated, 140 repeated, 40 skipped reservations. Qwen3-Coder-Next via parasail/bf16 and Claude Sonnet 4.6 via anthropic, fixed attempt budgets, 8192 hypothesis/RTL token limits, replicate label 11 (provider seed not sent). Control disables feedback; agent uses deterministic local Learner feedback, not LLM reflection. Budget-3 and budget-10 pilots are independent.

## Final budget-10 results

| Design | Qwen control | Qwen deterministic | Claude control | Claude deterministic |
|---|---:|---:|---:|---:|
| ALU64 | 22.54% | 0.56% | 19.12% | 26.28% |
| MAC | 0.00% | 0.00% | 0.00% | 0.00% |
| Systolic PE | 0.00% | 0.00% | 0.00% | 0.00% |
| FIFO | 0.00% | 0.00% | 0.00% | 0.00% |
| Register file | 0.00% | 0.00% | 0.00% | 0.00% |
| SRAM controller | 0.00% | 6.76% | 0.00% | 0.00% |
| Arbiter | 0.00% | 0.00% | 30.00% | 34.29% |
| Crossbar | 0.00% | 0.00% | 0.00% | 0.00% |
| NoC router | 1.60% | 0.00% | 0.53% | 1.60% |
| FSM | 1.05% | 1.05% | 1.05% | 1.05% |
| Address generator | 0.00% | 0.00% | 0.00% | 31.47% |
| Counter12 | 0.00% | 0.00% | 0.00% | 0.00% |
| **Mean** | 2.10% | 0.70% | 4.23% | 7.89% |

| Configuration | Successful campaigns | Evaluated | Repeated | Skipped | Mean verified reduction |
|---|---:|---:|---:|---:|---:|
| qwen control | 3/12 | 99 | 6 | 15 | 2.10% |
| qwen agent | 3/12 | 92 | 6 | 22 | 0.70% |
| claude control | 4/12 | 12 | 108 | 0 | 4.23% |
| claude agent | 5/12 | 108 | 10 | 2 | 7.89% |

## Figures

![System architecture](figures/04_architecture.svg)

![Design comparison](figures/01_design_results.svg)

![Convergence](figures/02_convergence.svg)

![Attempt disposition](figures/03_dispositions.svg)

## Data and provenance

- [Campaigns](data/campaigns.csv): 64 completed campaign rows.
- [Convergence](data/convergence.csv): 528 best-so-far checkpoints (not independent candidate evaluations).
- [Budget-3 candidate evidence](data/budget3_candidate_evidence.csv): 48 pilot attempt records.
- [Interrupted campaigns](data/interrupted_campaigns.csv): 13 original reservations, separate from successful replacement runs.
- [Summary](data/budget10_summary.csv), [matrix](data/budget10_design_matrix.csv), [mean convergence](data/budget10_mean_convergence.csv), [LaTeX table](tables/design_matrix.tex).
- [Pinned repository source references](data/repository_sources.json) and [original console-log SHA256 manifest](data/source_sha256.json).

This repository projection uses normalized CSV text from the supplied evidence package: spreadsheet extraction indices removed, local absolute experiment paths replaced by repository-relative paths, line endings normalized, and numeric formatting may differ at floating-point roundoff. Mean convergence is recomputed from the checkpoints. Counts, monotonicity, final outcomes, and arm aggregates were cross-checked. SVGs are text projections of the generated vector figures. Raw logs, full PDF/PNG exports, and original regeneration scripts are retained in the separately delivered evidence archive, not committed here. The SHA256 manifest identifies the original logs, which are not included in this branch.

## Interpretation

A positive score is the best eligible formally proved generic synthesis cell-count reduction relative to the reference. Zero retains the baseline and does not necessarily indicate a correctness failure. Evaluated does not mean formally proved. No routed area, timing, power, energy or workload claim is supported by this cohort. Budget-10 per-attempt formal verdicts and inference costs are not available in the console summary. One replicate per condition and differing serving providers limit causal/generalization claims. No independent re-audit of underlying local RTL, EDA or inference artifacts was performed.

Preserve the original experiment roots: `experiments/controlled-pilot-v1/`, `experiments/controlled-pilot-budget10/`, `experiments/controlled-expansion-v1/`, and `experiments/controlled-expansion-v1-retries/`. Original crossbar failures remain in the expansion root.

## Next cohort (proposed, not measured)

Restore the historical reflective Learner at c99eb49 on a separate review branch. Test cluster-hosted Qwen Designer (UChicago DSI or CS AI) with GLM Learner, matched controls and separately configurable novelty guidance. Keep V1 unchanged.
