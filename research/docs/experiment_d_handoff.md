# Experiment D handoff

Branch: `research/dac-exp-d-generalization-ppa`.
PR: https://github.com/belsguidetotech/RTLOpt/pull/24 (references #21).

Implemented D-specific authorization, strict four-design baseline admission,
locked resumable execution, compile/simulation/Yosys/EQY physical admission,
matched ORFS receipt/configuration checks, a manual per-design workflow and
source-bound Table V/CSV/LaTeX/SVG/PDF reconciliation. No paid calls, candidate
publication or remote physical jobs were performed. Frozen D protocol unchanged.
Experiment A-specific files and results match current main; issue #20 untouched.

Initial implementation/evidence commits are `e43b9a7` and `918466c`. The committed
rehearsal under `research/results/dac_exp_d/` refers to implementation `e43b9a7`:
four baseline audits and four-bundle freeze/resume/reconciliation passed, 36 slots
planned, zero D trials executed. All 30 table/figure outputs were hash-checked.
All four golden designs passed fresh local compilation, unchanged self-checking
simulation and Yosys. The 32 deterministic mutation controls had no EQY available;
they are controls, not independent D trials. Routed PPA and energy are unavailable.

Current main's A checkpoints (#22/#23, `14fa471`) were integrated to resolve PR
conflicts. Shared integration preserves A's price ceilings, credential fallback,
billable rejection receipts, generation recovery and final-attempt reflection
skip. D's additional Yosys requirement is cohort-specific. New D validation tests
cover compatibility; no A-specific source/test edits were needed.

Next development steps:

1. Confirm final PR CI and review the shared A/D runtime/schema reconciliation.
   Do not merge until that review passes.
2. Regenerate a new no-spend evidence directory against the integrated source
   using `research.exp_d_rehearsal`; retain the original checkpoint unchanged.
   Commands and baseline hashes are in `research/docs/experiment_d.md`.
3. Verify/approve separate D inference ceiling, actual Designer/Learner token
   rates, providers and secrets; approve all four baseline digests and an existing
   physical publication branch; approve 72 paired scoring runs and a physical
   monetary ceiling. A's budget is insufficient authorization for D.
4. Register the D-only workflow on the default branch through reviewed merge,
   then run its default no-spend mode with pinned OSS CAD (includes EQY). The
   local development host lacks EQY/OpenROAD/ORFS/Liberty, so real equivalence
   proof and routed PPA were not exercised here.
5. After explicit live authorization, execute and reconcile the 36 prospective
   slots. Restore prior bundles/common baselines at their original absolute paths
   for recovery. Reconcile ambiguous intents/run IDs and stale locks manually;
   never repeat uncertain paid requests. The workflow serializes publication on
   the shared approved branch. Official baseline artifact expires Dec 17, 2026.

All four imported reference reports are generic local baselines, not routed PPA.
Each live candidate requires a newly matched baseline/candidate routed pair.
Blocked/unfinished slots stay outside success denominators, historical MAC/ALU64
examples remain separate, and missing cost/physical/energy values remain unavailable.
