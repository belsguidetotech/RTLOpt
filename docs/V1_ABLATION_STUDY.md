# RTLRecipe V1 controlled ablation — separate research cohort

This implements the experiment plan in
`datasets/rtlrecipe_v1/ablation-plan-v1.json` without changing its frozen
selection, membership, seeds or attempt budget. The proposal file preserves its
original pre-implementation status. This execution adapter is **pending real
Mac/hosted qualification**; offline unit tests are not experimental results.

## Intervention

- A: repeated LLM Designer with a static initial behavioral-contract context,
  no historical or within-campaign experience and no tool/learner feedback.
- B: deterministic within-trial feedback and experience through the existing
  evidence-derived observation schema, without an LLM reflection.
- C: the same gates, feedback and observation schema, plus LLM Learner
  reflection and its explicitly unverified strategy.

A retains the identical initial context as B/C instead of removing the initial
behavioral contract. All arms use the existing Academy coordinator, deterministic
Evaluator and Learner scoring, novelty treatment, source lock, physical verifier
and paired ORFS backend. All three physically score candidates only after the
same compilation, native simulation, formal proof and synthesis gates pass.
The LLM is never an oracle or grader. A/B produce no fake LLM reflection receipt.

The six designs, three seeds, three arms and three slots per campaign give
54 scheduled campaigns / 162 attempt slots. Rotate A/B/C execution order across
paired blocks. Each attempt uses a newly launched Designer with requested seed
`3*campaign_seed + ordinal - 1` (33/34/35 for campaign seed 11). Learner uses
the campaign seed in C. Requested seeds do not establish independent samples.
The model settings, source hashes, toolchain and attempt budget are frozen; a
single native baseline report is prepared per design and shared **byte-for-byte**
across all its arms and seeds within a study. The prior pilot is never pooled
with the full study.

The arms are a joint feedback/search contrast A–B and incremental reflective
learning contrast B–C, not individual feature ablations of F01–F15. A fixed
attempt budget is not an equal-call, equal-token or equal-cost comparison.
Record actual model/provider routing; live providers may change despite matching
requested configuration. The source population is previously evaluated, not
held-out. Treat conclusions as exploratory paired comparisons clustered by
design, not independent attempt-level causal estimates.

## Run on the original Mac (no new persistent worktree)

Use the existing benchmark checkout, at this PR head or its reviewed successor.
Do not switch the original historical campaign checkout. Use your existing
OSS CAD Suite, GitHub CLI authentication and configured Designer/Learner
credentials (never paste credentials into logs). The scripts only transmit
the same authorized public design inputs and publish candidate RTL through the
existing physical worker. **Do not publish raw PPA outputs, traces or reports.**

```sh
BASE="$HOME/Desktop/skillbuilder/0ml/computing"
DATASET="$BASE/RTLOpt-dataset-expansion"
BENCH="$BASE/RTLOpt-benchmark-measurements"
PY="$DATASET/.venv/bin/python"
cd "$BENCH"
git status --short
git fetch origin research/v1-ablation-20261220
git switch --detach FETCH_HEAD
export PATH="$HOME/opt/oss-cad-suite/bin:$PATH"
export RTLOPT_LLM_SEND_SEED=1
export RTLOPT_LEARNER_SEND_SEED=1
unset RTLOPT_LEARNER_SEED

"$PY" -m pytest -q tests/test_ablation_control.py tests/test_ablation_study.py \
  tests/test_benchmark_grade.py tests/test_benchmark_closeout.py
"$PY" -m pytest -q
"$PY" -m ruff check agents/ablation_control.py agents/run_campaign.py \
  scripts/benchmark/ablation.py scripts/benchmark/ablation_audit.py \
  scripts/benchmark/grade.py tests/test_ablation_control.py tests/test_ablation_study.py
"$PY" -m ruff format --check agents/ablation_control.py agents/run_campaign.py \
  scripts/benchmark/ablation.py scripts/benchmark/ablation_audit.py \
  scripts/benchmark/grade.py tests/test_ablation_control.py tests/test_ablation_study.py
git diff --check
```

If formatting fails, format only the seven named Python files on the PR branch,
rerun the tests and commit/push before starting the pilot. Do not run a study
from a dirty checkout. The cloud environment lacks Academy, EDA and Ruff; the
new offline control tests and 26 benchmark unit tests ran there, but full
runtime integration and formatting must be checked on the Mac.

## Preview then qualify

```sh
"$PY" -m scripts.benchmark.ablation plan --pilot
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
PILOT="pilot-$STAMP"
"$PY" -m scripts.benchmark.ablation run --name "$PILOT" --pilot --execute
```

The pilot schedules only `rtllm_v21_adder_8bit`, seed 11, all three arms,
at most nine slots. It creates a fresh study directory inside the benchmark
checkout under `experiments/ablation-$PILOT/`, freezes the baseline, model,
source and EDA settings, and executes sequentially. It may launch hosted PPA
only for locally verified candidates. It runs actual LLM Designer calls in
each arm and real LLM Learner calls only in C. Each potential publication
branch is isolated by study, design, seed and arm.

Review `initial_report.json`: `qualifies: true` requires three **audited**
complete campaigns and at least one real routed candidate in each arm.
An all-no-gain pilot is fine. If a pilot fails or is interrupted, preserve
its evidence, diagnose it, and explicitly start a new named qualification
study only after resolving the blocker. Do not repeat a trial under the same
name. Inference failure consumes its slot and terminates that job; an
unexpected exception or failed receipt remains incomplete/rejected. There is
no automatic retry that could replace a negative outcome. Stop and investigate
if the pilot cannot qualify the controls; do not pretend an unmeasured arm
validated physical scoring.

## Full scheduled comparison

Only after the pilot passes and the user chooses to spend the larger budget:

```sh
PILOT_JSON="$BENCH/experiments/ablation-$PILOT/study.json"
FULL="full-$(date -u +%Y%m%dT%H%M%SZ)"
"$PY" -m scripts.benchmark.ablation plan
"$PY" -m scripts.benchmark.ablation run --name "$FULL" \
  --qualification "$PILOT_JSON" --execute
```

The full command independently re-audits the pilot and refuses dispatch if its
commit, model or toolchain changed. Do not switch the benchmark checkout while
the jobs run. Results are kept locally under the separate study directory.
The process continues across failed full-study jobs (reported incomplete),
not across failed pilot jobs. Use a distinct study name every time.

To collect audited local evidence, including unfinished schedules, on the
original committed runtime:

```sh
STUDY="$BENCH/experiments/ablation-$FULL/study.json"
OUT="$DATASET/experiments/ablation-analysis-$(date -u +%Y%m%dT%H%M%SZ).json"
"$PY" -m scripts.benchmark.ablation collect --study "$STUDY" --output "$OUT"
```

Each experiment is still an immutable ExperimentResult v2 receipt, but saves
as `ablation_result.json` and binds a separate `ablation_trace.json`. The
production historical grader refuses these receipts unless explicitly called
by the ablation collector with the study path. The independent control auditor
reconstructs the context from accepted evidence, checks feedback hashes,
seeds, source and toolchain settings, verifies physical eligibility and
worker measurement receipts, verifies real C reflections, and rejects
fabricated A/B reflections. It reuses the existing 14-task grading and routed
Pareto summary. Missing measurements remain unavailable.

The report contains per-arm scheduled and completed counts, per-pair
observed verdicts and complete-pair improvement differences, formal and
physical success, failure-to-pass transitions, recorded inference totals
and observed provider routing. The primary conservative improvement rate
uses completed improving trials over all scheduled trials; separately
report observed improvements in incomplete trials and missingness. No
independent promotion or hardware energy measurement is claimed. Do not
combine any study receipts with the 33 historical runs or the recovery cohort.

## Explicit unseeded replication option (provider capability amendment)

The first user-local pilot on 2026-12-20 stopped at Group A's hypothesis
request with HTTP 404 ("Filter by Parameters"). The endpoint inventory
showed neither SiliconFlow FP8 nor Amazon Bedrock for the selected Qwen
model advertising seed support. This was a failed qualification, not an
optimization outcome. Preserve that directory.

To retain Qwen/SiliconFlow, use the separately versioned, opt-in
`ablation-sampling-amendment-v1.json`. In the unseeded protocol, the
scheduled integers 11/23/37 (and derived Designer attempt integers) are
local repetition identifiers only; **no seed is sent to the hosted provider**.
A local `RTLOPT_LLM_SEED` does not control remote sampling. The same
three A/B/C interventions, original oracles, gates, provider pin, no
fallbacks, data-collection restriction and attempt budgets remain fixed.
Compare within design/repetition-label blocks, not common provider RNG
streams. No independence or determinism claim; never pool the seeded and
unseeded protocols.

After fetching this amendment and passing local tests, use:

```sh
export RTLOPT_LLM_SEND_SEED=0
export RTLOPT_LEARNER_SEND_SEED=0
unset RTLOPT_LEARNER_SEED
PILOT="pilot-u-$(date -u +%Y%m%dT%H%M%SZ)"
"$PY" -m scripts.benchmark.ablation run --name "$PILOT" \
  --pilot --sampling-mode unseeded --execute
```

Only with the new unseeded pilot's `qualifies: true`:

```sh
PILOT_JSON="$BENCH/experiments/ablation-$PILOT/study.json"
FULL="full-u-$(date -u +%Y%m%dT%H%M%SZ)"
"$PY" -m scripts.benchmark.ablation run --name "$FULL" \
  --qualification "$PILOT_JSON" --sampling-mode unseeded --execute
```

The default seeded protocol is unchanged and refuses unseeded
configuration. A mismatch between the explicit protocol and either agent's
seed-sending flag fails before baseline preparation. The study binds the
amendment digest and trace/receipt audits check the actual
`seed_parameter_sent` flags for both agents. A full study cannot qualify
against a pilot of the other sampling protocol.

## Seeded provider qualification: hypothesis response validation

A second local qualification on 2026-12-20 used Qwen3-Coder-Next via Parasail
with provider-directed seeds. The hypothesis call returned normally (583
completion tokens, 2709 prompt tokens, seed transmitted) but the strict F12
validator rejected its response. The original failure receipt does not identify
the violated field. This is not evidence of truncation or a physical failure.
The shared hypothesis prompt now enumerates the exact fields, types, bounds
and allowed obligation IDs. Rejections retain sanitized validation details
without raw response content. No shape rule, verification gate or attempt
budget was relaxed; there is no automatic hypothesis retry. Preserve both
failed qualification studies and start a fresh seeded pilot at the new commit.
The full study must use that same qualified commit and provider configuration.
