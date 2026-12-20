# RTLRecipe V1 — frozen 33-campaign closeout

## Reported results, 2026-12-20

The terminal inventory contains exactly six cohort roots, 33 complete campaigns and 49 registered original designs. These are **reported campaign verdicts**, awaiting a fresh complete local receipt audit. The inventory is frozen in `datasets/rtlrecipe_v1/closeout-cohort-20261220.json`. Its source lock remains unchanged.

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

These are default-activity power estimates and timing slack, not measured silicon energy or Fmax improvements. Small effects warrant an independently pinned rerun/noise assessment before promotion. The earlier receipts say no independent promotion. The full 33-campaign attempt-level analysis remains pending.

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

This is offline. It validates the original source lock, exact cohort paths, individual campaign statuses, three-attempt budget, all 14 task records per attempt, candidate uniqueness, rejected receipts and raw result hashes. It refuses partial or changed populations. It runs the existing deterministic grader without inference or hosted physical dispatch. Expected: 33 valid campaigns, 99 attempt records, 1,386 task records. Do not assert those last two counts until the audit passes.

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
