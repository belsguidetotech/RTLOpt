# Experiment D no-spend evidence

This bundle records implementation `e43b9a7` on November 17, 2026.
It contains **36 planned independent slots and zero executed D trials**.
No model requests or remote physical jobs were dispatched. There are no
experimental PPA improvements, success rates or measured inference charges.

- [Rehearsal receipt](rehearsal/rehearsal.json): four strict official baseline
  audits, frozen protocol/input hashes, explicit live blockers and allocations.
- [Table V CSV](rehearsal/reconciled/table5_cross_design_generalization.csv)
  and [LaTeX](rehearsal/reconciled/table5_cross_design_generalization.tex).
- [Success figure SVG](rehearsal/reconciled/figure_d_success_at_k.svg)
  and [PDF](rehearsal/reconciled/figure_d_success_at_k.pdf). All eleven figure
  pairs preserve missing measurements as unavailable.
- [Source inventory](rehearsal/reconciled/table5_inputs.json) and
  [output hashes](rehearsal/reconciled/figure_sources.json). Per-design frozen
  schedules, source hashes, budgets, readiness and blocked slots are included.
- [Fresh local golden checks](local_golden_baseline_summary.json): all four
  golden designs passed compilation, unchanged simulation and Yosys. Generic
  cell counts are local synthesis observations; they are not routed PPA.
- [Local mutation controls](local_control_summary.json): 32 deterministic
  controls, 29/30 available-check detections, no local EQY proof attempts.
  Raw control logs remain at the recorded local temporary directory and are
  not distributed in this summary bundle. Reproduction commands are provided
  in the [operator runbook](../../docs/experiment_d.md).

Absolute paths in immutable receipts refer to the originating checkout. Restore
bundles and common baselines to those paths before auditing live receipts, or
regenerate a fresh no-spend bundle in a new directory. Golden reports retrieved
from workflow 44145473400 are separately hash-pinned in the runbook; those
reports contain no routed PPA. This bundle does not authorize a live run.
