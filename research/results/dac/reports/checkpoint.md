# DAC checkpoint — 2026-11-17

Working branch: `research/dac-experiment-implementation`. Execution authorization:
**offline only**. No live model calls, credential reads, paid inference, remote
physical dispatches, or commercial EDA jobs were performed. Implementation work
is stopped after pushing this checkpoint so subsequent work can resume from GitHub.

## Saved implementation

- `research/trial_executor.py` and `research/trial_runtime.py`: immutable plans,
  frozen input/source hashes, matched budgets, stage intents/receipts, conservative
  model-call/token reservations, feedback blinding, evidence validation, duplicate
  run rejection, and idempotent/fail-closed resume.
- Existing Designer, Evaluator, Learner, Coordinator and physical adapters are
  reused. Frozen agents, benchmarks, physical settings and toolchain pins were not changed.
- The exact authoritative protocol is versioned in
  `research/protocols/rtlrecipe_8families_14checks.yaml`.
- Offline recovery/mutation runners, reporting, runbooks, claim matrices,
  lightweight raw evidence, tables and vector figures are preserved.
- Implementation commits preceding this results checkpoint:
  `674be17`, `4938525`, and `be1891f`.

## Experiments actually executed

**B — synthetic offline recovery:** `../raw/recovery/recovery.json` contains
11 deterministic faults × two strategies × three timing repetitions = 66
observations. These are synthetic callbacks exercising production persistence,
provenance, dispatch-intent and evidence validation logic, not hardware runs.
Stateful recovery had 15 completed synthetic workloads, 9 correctness rejections,
and 9 blocked observations. Stateless restart had 24 completed workloads and
9 correctness rejections. Duplicate synthetic local-gate callbacks were 0 versus
90; duplicate synthetic dispatches were 0 versus 15. Blocking missing/tampered or
partial evidence is preserved as blocking, not relabeled successful recovery.
Timing measures local software work only. Repetitions are not independent RTL
optimization trials.

**C — real local RTL mutation checks:** `../raw/verification/verification.json`
contains eight cases: six known faults and two historical candidate controls.
Icarus compilation/simulation detected five faults; a rare ALU fault passed weak
screening despite a retained constructive counterexample. Weak-screening false
acceptance was 1/6 for this selected mutation set. Across the exact fourteen-check
matrix: 35 PASS, 5 FAIL, 13 NOT_RUN, 59 UNAVAILABLE, 0 NOT_APPLICABLE. Full-suite
detection and false-acceptance rates remain unavailable: the complete formal and
physical suite did not run. Structural lint, interface/input integrity,
synthesis feasibility and bounded local runtime checks also executed.

**A — optimization ablation:** dry-run and resume validation only. Three frozen
Counter12 trial records under `../trials/` are `BLOCKED_NOT_EXECUTED`. There were
zero independent model-generated optimization trials and zero new physical
scoring runs. Success@K, PPA gains, acceptance rates and inference costs remain null.

**D — generalization:** static manifest/physical-contract checks passed for
Counter12, MAC, ALU64 and FSM. `../manifests/generalization_readiness.json` records
runtime blockers; `generalization_schedule.json` preserves the unexecuted
36-trial scale-up plan. No new cross-design optimization outcomes were measured.

Historical intermediate verification runs are retained separately under
`../raw/verification_provisional/` and `../raw/verification_v1/`; they are excluded
from final statistics. Figure 2 and Figure 4 explicitly show unavailable live
optimization/PPA outcomes; they are not measured improvement curves.

## WIP and remaining blockers

The real-inference/remote-physical runtime is **WIP pending live end-to-end
validation**. Its offline stage, budget, blinding and resume tests passed; that
does not certify a live campaign, hosted-model accounting, remote job cancellation,
or industrial EDA recovery. Wall-time reservations and stage limits need validation
against real job behavior before any confirmatory use. The measured-trajectory
adapter for Figure 4 is pending actual comparable physical records.

The required reviewed frozen Counter12 baseline report is absent from this
worktree. The tracked `reports/baseline_report.json` belongs to another design and
was not substituted. Local EQY and OpenROAD are unavailable. Assertion/coverage,
matched mapping, STA, physical implementation/DRC, power, energy and verified
Pareto claims require their actual tools and hash-bound evidence. No missing
check is converted to a proof or improvement.

Live work also requires explicit operator authorization, approved inference
pricing/spending cap, a fixed available model/provider, runner quota/access and a
matching remote publication branch. The pilot ceiling is 18 model calls,
144,000 total allocated tokens, six paired scoring runs (up to 12 implementations).
These are planned maxima, not measured resource consumption or a dollar estimate.

## Saved results and reproduction

- Main report: `experiment_report.md`.
- Reproduction instructions: `reproduction_runbook.md`.
- Four CSV/LaTeX tables: `../tables/`.
- Four PDF/SVG vector figures and Mermaid: `../figures/`.
- Trial records: `../trials/`; raw evidence: `../raw/`.
- Protocol/plan/source/tool/input hashes: `../manifests/`.
- Claim matrices: `claim_to_evidence.csv` and `check_claim_to_evidence.csv`.
- Incomplete work: `incomplete_experiments.md`.

Do not edit an existing frozen plan or raw report. Reproduce new observations in
a fresh results directory, keeping historical, synthetic and independent trial
cohorts separate. `--dry-run --resume` revalidates the existing pilot without
inference or EDA dispatch.

## Checkpoint validation

- `git status --short` inspected before staging; only the generated DAC bundle remained uncommitted.
- Ruff lint and format checks passed.
- Full available offline pytest: **454 passed, 15 subtests passed**.
- `git diff --check` and staged diff checks passed after applying scoped attributes
  that preserve immutable raw tool whitespace and CSV CRLF bytes.
- The checkpoint commit uses `[skip ci]` to honor the offline-only restriction;
  no remote verification/EDA workflow is intentionally triggered by the push.
- No subagents or experiment jobs remain active after the checkpoint.
