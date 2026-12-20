# RTLRecipe V1 — frozen 33-campaign closeout

## Reported results, 2026-12-20

The terminal inventory contains exactly six cohort roots, 33 complete campaigns and 49 registered original designs. The local receipt audit and supplemental grading both completed successfully on the original Mac evidence (user-reported terminal results, 2026-12-20). The inventory is frozen in `datasets/rtlrecipe_v1/closeout-cohort-20261220.json`. Its source lock remains unchanged.

| Campaign verdict | Count |
|---|---:|
| IMPROVEMENT | 2 |
| TRADEOFF | 6 |
| NO_GAIN | 10 |
| REGRESSION | 1 |
| NOT_MEASURED | 14 |
| Total | 33 |

19/33 obtained a measured campaign verdict (57.6%). Improvement was reported for 2/33 (6.1%) overall, or 2/19 (10.5%) among measured campaigns. Do not treat the unmeasured as proven regressions or exclude them from the overall denominator. Identity PPA is not an autonomous improvement.

The earlier user-provided 19-campaign graded subset (57 attempts, 798 task records, 17 routed candidate comparisons) yielded these two worker-reported improvements, not independent promotion:

| Design | Candidate | Worker run | Final standard-cell area | Estimated power change | Setup WNS change |
|---|---|---|---:|---:|---:|
| 16-bit adder | 24a38a249a27 | [50566173928](https://github.com/belsguidetotech/RTLOpt/actions/runs/50566173928) | unchanged | -0.5511% | +0.0424 ns |
| 8-bit adder | 93c05282794e | [50566713030](https://github.com/belsguidetotech/RTLOpt/actions/runs/50566713030) | unchanged | -1.4137% | +0.0145 ns |

These are default-activity power estimates and timing slack, not measured silicon energy or Fmax improvements. Small effects warrant an independently pinned rerun/noise assessment before promotion. The earlier receipts say no independent promotion. The full 33-campaign receipt audit now passes. The two reported gains still require independent replay.

## Audited historical cohort — supplemental closeout, 2026-12-20

Evidence: user-provided terminal output from `scripts.benchmark.closeout grade` at runtime revision `7b307a7`. The Mac reported 26 regression tests and 4 subtests passing. Both offline and supplemental receipt audits accepted all 33 campaigns with zero rejected receipts. Raw data remain local; the checksums below identify the reported files, not a second independent audit.

- Registered: 49 designs; included: 33; native qualification failed: 7; identity qualification failed: 5; physical contract held: 4.
- 99 scheduled/recorded attempts: 66 evaluated, 18 repeated, 15 skipped.
- 1,386/1,386 task records (100% record coverage); no implication of 100% measured coverage.
- 19 routed campaigns, 32 routed candidates. 2/33 worker-reported improved campaigns (6.06%), 2/19 measured campaigns (10.53%), 2/32 measured candidates (6.25%).
- Independent promotion: 0.
- Offline grades SHA-256: `cc6ec4fc842b4262b0010493349a44d8ef6ee86e1edc01059a7690d37142530a`.
- Supplemental grades SHA-256: `fa764d6a86e6e7c998b55e605abc947f7e98b1547f7563d3810d3e74dc752bd2`.
- Supplemental policy SHA-256: `4dfc2b996399de91dfb67ab812a8d8c7057374d649739ca2143ca36b0e2b0ebf`.

| Task | Status counts (99 attempts per row) |
|---|---|
| T01 | PASS 32; PARTIAL 34; NOT_RUN 33 |
| T02 | PASS 66; NOT_RUN 33 |
| T03 | MEASURED 65; PARTIAL 1; NOT_MEASURED 33 |
| T04 | PASS 48; FAIL 18; NOT_RUN 33 |
| T05 | NOT_MEASURED 99 |
| T06 | PROVED 32; ERROR 6; INCONCLUSIVE 10; NOT_RUN 51 |
| T07 | PASS 48; NOT_RUN 51 |
| T08 | MEASURED 29; NOT_MEASURED 70 |
| T09 | PASS 32; NOT_MEASURED 67 |
| T10 | PARTIAL 32; NOT_MEASURED 67 |
| T11 | MEASURED 32; NOT_MEASURED 67 |
| T12 | NOT_MEASURED 99 |
| T13 | PARTIAL 99 |
| T14 | IMPROVEMENT 2; TRADEOFF 7; NO_GAIN 19; REGRESSION 4; NOT_MEASURED 67 |

### Research findings and next actions

| Observation | Interpretation | Next action |
|---|---|---|
| 33/99 attempts repeated or skipped | Only 66 attempts reached evaluation; novelty/search efficiency is a bottleneck, not a correctness failure by itself. | Compare matched search/feedback arms and track dispositions. |
| 18/66 evaluated candidates failed original native simulation | Compilation alone is not functional correctness. | Audit failure reasons and evaluate correctness-aware repair with unchanged original testbenches. |
| 16/48 proof attempts were ERROR or INCONCLUSIVE | Unproved is not inequivalent. 32/48 were proved. | Separate infrastructure errors from proof unknowns; test interface-only matching and sound PDR fallback on retained candidates. Do not admit unproved candidates. |
| 32/99 candidates reached routed evaluation | Physical results are conditional on admission gates. | Report both all-attempt and admitted-candidate denominators. |
| 2/32 routed candidates improved; 7 tradeoffs, 19 no-gains, 4 regressions | Functional/formal success alone does not ensure PPA gain. | Replay both small gains independently and evaluate exploration policy using paired experiments. |
| T03 improved from zero to 65 measured, one partial; T08 from zero to 29 measured | Supplemental measurements improve coverage without changing T14 outcomes. | Inspect partial/unavailable reasons. |
| T05 and T12 remain unmeasured; T10 and T13 partial | Missing assertion/coverage, activity/energy, full physical-rule or resource evidence prevents complete numeric scoring. Cause of T05 failure must be diagnosed from local logs, not assumed. | Continue tool qualification, keep status/reason explicit, never backfill generated verification data. |

Historical runtime stratification: 28 campaigns on `6eedb92d97c23bf17b59750676a16acfecf45c58` (2 improved, 5 tradeoff, 8 no gain, 1 regression, 12 not measured); 5 campaigns on `cf79d819bf65c42e4856d473751a74d6c2433a55` (0 improved, 1 tradeoff, 2 no gain, 0 regression, 2 not measured). The 18 L1 and 15 L2 campaigns span all five functional domains; no completed L3–L5 campaign in this cohort. These are descriptive historical results, not randomized comparisons.

Freeze these counts and evidence identities before any new experiment. Ablation runs and recovery runs are new cohorts, with independent result directories and explicitly named runtime versions. Do not pool them with the historical 33 or revise the original denominators.

## Run on the Mac, using an existing separate benchmark checkout

Do not switch or rewrite the historical campaign checkout. In the existing benchmark checkout, obtain the reviewed closeout revision and run regressions. Then, with the existing OSS CAD tools on PATH:

```sh
BASE="$HOME/Desktop/skillbuilder/0ml/computing"
ACTIVE="$BASE/RTLOpt-framework-f11-f15"
DATASET="$BASE/RTLOpt-dataset-expansion"
BENCH="$BASE/RTLOpt-benchmark-measurements"
PY="$DATASET/.venv/bin/python"
cd "$BENCH"
export PATH="$HOME/opt/oss-cad-suite/bin:$PATH"

OUT="$DATASET/experiments/v1-closeout-$(date -u +%Y%m%dT%H%M%SZ)"
"$PY" -m scripts.benchmark.closeout grade --active "$ACTIVE" --output-dir "$OUT"
```

This is offline. It validates the original source lock, exact cohort paths, individual campaign statuses, three-attempt budget, all 14 task records per attempt, candidate uniqueness, rejected receipts and raw result hashes. It refuses partial or changed populations. It runs the existing deterministic grader without inference or hosted physical dispatch. Expected: 33 valid campaigns, 99 attempt records, 1,386 task records. The local audit passed all these counts on 2026-12-20.

### Supplemental measurements

Use a fresh output directory and freeze a compiler-aware policy; use the pinned Liberty file already on disk. Do not overwrite the previous policy or raw receipts.

```sh
LIB="$BASE/OpenROAD-flow-scripts-pinned/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
POLICY="$DATASET/experiments/v1-closeout-policy-$STAMP.json"
"$PY" -m scripts.benchmark.measurements freeze \
  --output "$POLICY" --liberty "$LIB" --cxx "$(xcrun --find clang++)" --make "$(command -v make)"

SUP="$DATASET/experiments/v1-closeout-supplement-$STAMP"
"$PY" -m scripts.benchmark.closeout grade --active "$ACTIVE" --output-dir "$SUP" \
  --measurement-policy "$POLICY"
```

This is local supplemental EDA only. It can enrich T03/T05/T08, without altering existing T14 verdicts; T05 line coverage remains partial relative to assertion coverage, and T12 activity-based energy is not retroactively invented. T10 historic compact physical receipts remain partial when DRC evidence was not retained. Tool or unsupported-test failures remain explicit. Retain numeric zeros as observations and absent numeric fields as NOT_RECORDED in CSVs. Preserve raw grades.json unchanged, including optional null fields; the separate reports contain explicit nonempty status/reason fields.

Output: `grades.json` plus `reports/{cohort_summary.json,dataset_manifest.json,design_summary.csv,attempt_summary.csv,attempt_grades.csv,task_summary.csv,failure_analysis.csv,ppa_comparison.csv,trajectory_transitions.csv,research_results.md}`. CSVs have no empty cells. All 49 designs are included in the dataset inventory; only 33 admitted campaigns are graded. PPA CSV contains comparable evidence only, including separate pre-layout and routed endpoints. It is not meaningful to average slack percentages, area and power as a single score. No raw PPA outputs, private paths, prompts or measurement logs should be committed. Share only aggregate summary and reviewed derived tables.

## Controlled ablation

See `datasets/rtlrecipe_v1/ablation-plan-v1.json`. Six qualified designs selected by predeclared level/domain strata and hash order, not by improvement labels; 3 seeds, 3 arms, 3 attempts per campaign = 54 scheduled campaigns and 162 attempt slots. Public previously evaluated subset, not a held-out test. Record same runtime, prompt, model/provider, per-attempt seed schedule, oracle and physical pins before dispatch.

A: blinded repeated Designer, no feedback or accumulated experience. B: deterministic tool-feedback search and deterministic experience, no LLM reflection. C: full RTLRecipe with the same feedback and experience contract plus LLM reflection. Keep the same hard gates and scoring in every arm. A/B tests feedback/search together; B/C estimates the incremental LLM reflection under the matched state contract. A separate no-experience arm may isolate experience later. A fixed attempt budget does not equal cost/tokens; report both.

**Not yet executable as a controlled ablation.** The existing production runner requires auto feedback and a valid LLM reflection after each completed attempt. The original grader validates that chain. Implement separate control-mode ledger/evidence and audit contracts first, with tests for feedback blinding, deterministic feedback binding, model-call accounting, and identical physical admission; do not pretend `--feedback-mode none` is currently a runnable complete campaign. Run one qualification experiment per arm on a fresh output and then the locked plan. Existing historical trajectories are descriptive, not causal ablation evidence.

## Paper closeout

After the offline cohort audit and optional supplements, write the paper with the 49-design admission funnel, cohort/revision stratification, attempt-stage attrition, failure taxonomy and transitions, PPA paired comparisons and the independent replay of both reported gains. Report missing data and small effects. Do not add optimization features or reinterpret historical results before the controlled comparison.
