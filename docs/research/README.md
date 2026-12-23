# RTLRecipe research log

This is the versioned research notebook for RTLRecipe / RTLOpt, separate from the [runtime README](../../README.md). It connects experimental observations, root-cause analysis, implementation decisions, regression results, and paper-ready evidence. It is maintained alongside the code so that future experiments can be interpreted in the context of the changes that motivated them.

## Versions

| Version | Evidence cut-off | Contents | Status |
|---|---|---|---|
| [Version 1](v1.md) | 2026-12-19 | 20 findings (R01–R20), baseline qualification, five native pilot campaigns, F01–F15 evidence, F09 CDC qualification, two formal case studies, proposed F16, research questions and roadmap | Initial frozen snapshot |

| [Version 2](v2.md) | 2026-12-20 | R21–R26, 19 campaigns and 17 worker receipts, three formal and four physical holds, benchmark task specification | Evidence update; no independent replay |

| [Version 3](v3.md) | 2026-12-20 | R27–R28, live L2 batch 1 identity results, ALU formal and Booth mapping blocks | Interim identity checkpoint |

| [Version 4](v4.md) | 2026-12-20 | R29–R33, audited 19 campaigns and 57 attempts, failure taxonomy, all 14 task grades, recorded resource use and F16–F18 plan | Historical evidence audit; no independent replay |

| [Version 5](v5.md) | 2026-12-20 | R34–R36, supplemental measurements, coverage compiler mismatch, mapping failures and layout-based energy protocol | Partial evaluation; live coverage fix pending |

| [Version 6](v6.md) | 2026-12-23 | R37–R46, frozen F18 87-slot cohort, learner trajectories, completed independent replay, formal case studies, four V1 claims, F19/F20 reliability and benchmark roadmap | Experimental closeout; 10/10 primary replays passed; statistical analysis pending |

Latest: **[Version 6](v6.md)**. Frozen F18: 81 of 87 scheduled slots complete after designated infrastructure recovery, 306 exported attempts and 885 events, 10 primary strict worker candidates, all independently reproduced. Statistical analysis and manuscript preparation are next.

Version 5: Added 38 lint and 14 paired mapping measurements; coverage build and mapping failures remain under diagnosis.

Version 4: Historical grading accepted 19 campaigns with zero rejected records; 17 candidates received routed comparisons.

Version 3: Three L2 batch 1 identities qualified; two remain blocked.

Version 2: Nine of 19 campaigns were not measured; two measured improvements remain worker-level only. Version 1 remains immutable.

Version 1: Its source records report 42 of 49 screened designs passed compilation, original simulation and generic synthesis; six of 15 optimization attempt slots reached physical comparison; no strict improvement was selected in the five pilots. The supplemental serial-to-parallel proof covered all nine external output bits. F16 integration and further routed results remain pending. See the snapshot for denominators, provenance and limits.

## Historical research checkpoints

The following snapshots preserve earlier observations and proposed
research directions. Their interim counts and pending statuses are
historical, not the final V1 experimental results.

- [December 21 — F16/F17 model qualification](history/v6-model-qualification-20261221.md)
- [December 21 — Model qualification follow-ups](history/v7-model-qualification-20261221.md)
- [December 22 — Interim F18 and architecture-aware research](history/v6-f18-interim-20261222.md)

## Research iteration procedure

```mermaid
flowchart LR
    A[Experiment and frozen evidence] --> B[Finding and observed result]
    B --> C[Reason and analysis]
    C --> D[Proposed system change]
    D --> E[Regression and matched experiment]
    E --> F[Results, limits and new questions]
    F --> G[Versioned research log and commit]
    G --> A
```

1. Preserve observations before modifying the runtime, tools or inputs. Retain negative outcomes, duplicates, skips, absent measurements and errors.
2. Give each finding a stable `Rxx` ID. Distinguish the symptom from its established cause or suspected explanation. Link implementation feature IDs (`Fxx`) separately.
3. Record the proposed solution and its exact change/commit, then the actual regression and live experiment result. Do not label a proposal or passing unit test as proven optimization efficacy.
4. Keep original design, specification, testbench, vectors and reference data frozen. Clearly distinguish reviewed infrastructure and tool-derived physical constraints from original data. Never generate or edit a benchmark oracle to help a candidate pass.
5. At each research checkpoint, add `v2.md`, `v3.md`, etc. with a new evidence cut-off and a short changelog (new findings, changed conclusions, new evidence, remaining gaps). Carry forward stable IDs and link to the earlier snapshot. Update the version table and latest link here. Preserve earlier snapshots; record corrections in the next version rather than silently rewriting history. Commit the files together. Use a documentation-only commit or PR, avoiding active experiment branches and unrelated local changes.

## Template for a new finding or follow-up

Copy the following structure into the next version. A finding may have multiple follow-ups across versions.

```markdown
### Rxx — Short finding title
- Date / version:
- Status: OBSERVED | HYPOTHESIS | PROPOSED | IMPLEMENTED | REGRESSION_PASS | PROVED | PHYSICAL_QUALIFIED | MEASURED | BLOCKED
- Finding / problem: What happened? Which expected behavior was not met?
- Reason: Confirmed cause, or clearly labeled hypothesis.
- Analysis: Relevant RTL, tool behavior, experimental conditions, alternatives and limits.
- Solution: Proposed or implemented change, linked Fxx ID and exact code commit.
- Experiment: Baseline/control, candidate, design ID, immutable source and oracle hashes,
  runtime commit, tool/PDK/scenario, model/seed/budget, and method.
- Result: Actual gate outcomes, before/after values, units, denominators, and verdict.
  State NOT_RUN / NOT_MEASURED / UNKNOWN explicitly rather than inventing zero.
- Data and evidence: Local evidence identifiers, candidate ID, GitHub workflow run ID,
  proof coverage, recorded assumptions, and independent-replay status as applicable.
- Diagram: Mermaid block or repository-relative diagram link when it explains the finding.
- Limitations / paper claim: What the results support, and what remains unproven.
- Next action: Regression, controlled evaluation, follow-up experiment or closeout.
```

For quantitative tables, distinguish candidate-level counts from design-level counts, identity controls, and screened baselines. Keep original evidence and derived summaries separate. Do not infer causality from chronology or claim hardware energy measurement from estimated power.

## Evidence and publication policy

- Commit research summaries, charts/diagrams, source provenance and references to run IDs; keep raw PPA artifacts, raw experiment directories, credentials, private endpoint tokens, and private local paths out of the repository. No workflow artifact uploads are introduced by this log.
- Code and verification policy changes are separately reviewed. A successful hosted worker is not independent replay or candidate promotion. A supplemental proof must be admitted by the normal evaluator before physical dispatch.
- Use [F09 qualification](../F09_QUALIFICATION.md), [F11–F15 closeout](../F11_F15_CLOSEOUT.md), [optimization framework](../OPTIMIZATION_V2.md), [native pilot instructions](../RTLLM_NATIVE_PILOT.md), and [historical evidence index](../HISTORICAL_MANIFEST.json) for implementation and earlier experiment context.
- Before paper submission, verify raw evidence against the exact archived campaign and compute a separate, reproducible results table. This log is a working research record, not a peer-reviewed result or a replacement for the benchmark.

