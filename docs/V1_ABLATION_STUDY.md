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
"$PY" -m scripts.benchmark.ablation run --name "$PILOT" --pilot \
  --identity-branch research/v1-ablation-20261220 --execute
```

The pilot schedules only `rtllm_v21_adder_8bit`, seed 11, all three arms,
at most nine slots. It creates a fresh study directory inside the benchmark
checkout under `experiments/ablation-$PILOT/`, freezes the baseline, model,
source and EDA settings, and executes sequentially. It may launch hosted PPA
only for locally verified candidates. It runs actual LLM Designer calls in
each arm and real LLM Learner calls only in C. Each potential publication
branch is isolated by study, design, seed and arm.

Review `initial_report.json` and its `qualification_checks`. The prospective
qualification amendment described below requires a separate deterministic
identity worker pass, all three audited campaigns completing three slots,
successful dispatch receipts and valid measurement for every physically
eligible attempt. A genuinely ineligible arm may have zero routed candidates.
An all-no-gain or all-ineligible pilot is fine; it is not evidence of an
optimization gain. If a pilot fails or is interrupted, preserve its evidence,
diagnose it, and start a new named qualification only after resolving an
infrastructure/control blocker. Do not repeat a qualified negative outcome.
An unrecovered inference failure consumes its slot and terminates that job;
an unexpected exception or failed receipt remains incomplete/rejected.
No automatic retry replaces a negative design outcome. See the prospective
F16 reflection-format correction amendment below.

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
  --pilot --sampling-mode unseeded \
  --identity-branch research/v1-ablation-20261220 --execute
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

## Outcome-independent qualification amendment (2026-12-21)

The completed seeded pilot at revision `0af77d2f7c16` had 3, 0 and 1
physically measured candidates in A, B and C. Arm B was an audited
negative/unmeasured result, not a worker outage. The former requirement
that every arm produce a routed candidate conditioned full-study admission
on an experimental outcome. It has been replaced prospectively, before the
54-campaign comparison. Keep the original pilot and its false qualification
unchanged; use the original runtime to collect old-schema receipts.

The amendment is recorded in
`datasets/rtlrecipe_v1/ablation-qualification-amendment-v1.json`.
New v2 studies bind its SHA-256. The pilot now dispatches one separate
byte-identical reference candidate using the existing reviewed expansion
identity workflow. `--identity-branch` must point to the exact local committed
runtime. The worker result is validated against the source lock, physical
pins, commit and input hashes; the local receipt and its digest are bound
to the study. This is an independent-of-model identity calibration, not
independent routed replay, and is excluded from the nine pilot attempts
and all 162 full-study attempt slots. No LLM call is used in the calibration.

The independent control auditor recomputes physical eligibility from the
production predicate and distinguishes `NOT_ADMITTED`, `MEASURED`, and
`UNAVAILABLE`. Missing/failed worker measurements for **eligible** candidates
still block pilot qualification. The three A/B/C arms need not have any
eligible candidates, provided the separate identity and every audit passes.
The full launch revalidates the pilot at the same commit and controls.
No model, prompt, gates, source files, experimental treatments, sample,
seed schedule or scoring change was made by this amendment. All previously
incomplete/negative pilot receipts are preserved and excluded from the full
cohort. Report this post-pilot, pre-full change in the paper.


## F16 reflection-format correction (prospective, 2026-12-21)

A Claude Sonnet 4.6 Arm C pilot produced a successful completion (finish
reason stop, 1,073 completion tokens out of 4,096) that failed the Learner
JSON contract (INVALID_JSON). A Qwen Arm C run later reached the same
mandatory reflection failure path after a successful physical measurement;
its specific failure code must be read from the original reflection receipt.

This amendment allows exactly one corrective inference request for an
otherwise completed Learner response that fails the JSON/field contract.
The same evidence, model, pinned route, seed policy, temperature and token
cap remain fixed; only the corrective instruction changes. No rejected
response text is fed back into the model. The original parser constraints
and all RTL, simulation, equivalence, synthesis and physical gates remain
unchanged. No provider feature negotiation or silent model substitution is
introduced. Truncated responses, API errors and verification failures do
not trigger this format retry. If the correction fails, the mandatory
reflection still fails closed; no deterministic fallback impersonates arm C.

The reflection receipt records both inference events and validation outcomes
when a correction is required. Independent ablation and historical grading
enumerate each event; old receipts retain their single-event interpretation.
A correction is not a new RTL proposal or an additional attempt slot, but
its tokens, latency, inference calls and reported cost count. A/B never call
the Learner. An infrastructure failure after exhaustion remains incomplete.

This is a new frozen source revision and protocol. Preserve all original
Qwen and Claude studies, including incomplete jobs and negative outcomes.
Do not resume them with the amended source, pool old/new revisions into a
single controlled comparison, or use an earlier pilot to qualify a new full
study. A new qualification for each model/routing/sampling configuration is
required before new 54-campaign studies. Offline regression tests establish
format handling only, not a successful hosted pilot or an optimization gain.
