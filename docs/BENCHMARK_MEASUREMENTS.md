# Benchmark supplemental measurement checkpoint

This package is a separate, opt-in evaluation path. Do not change the checkout
or revision of an active optimization campaign. No Designer/Learner calls,
production gate changes, changes to original inputs, or PPA artifact uploads.

## Scope

- T03: paired Verilator lint, with diagnostics and counts (not a universal
  quality score). Source-controlled lint/coverage suppression is not rewarded.
- T05: Verilator line instrumentation over the exact original testbench and
  original runtime bytes (declared include expansion only). Assert support
  enabled; DUT-only executed line counts exclude harness lines. The original
  simulation gate remains authoritative. Unsupported native tests, missing
  coverage or failure markers do not become passes. Assertion coverage is
  still unmeasured; a successful supplemental test is partial T05 evidence.
- T08: paired local pre-layout mapping uses the existing Yosys/ABC adapter and
  only the exact Liberty SHA specified by the original physical pins. If the
  original evaluation already supplies mapped area, retain it. Future ORFS
  compact receipts also expose synthesis-stage area; distinguish ORFS
  synthesis-stage and local mapping methods when aggregating a cohort.
- T10: future successful worker receipts export numeric setup/hold, detailed
  route DRC and antenna counts, mapped area/count, final implementation LEC
  status and source-report hashes. No raw physical files or private paths.
  Older compact receipts remain partial; do not backfill discarded counts.
  These are detailed-route checks, not full foundry signoff.
- T01, T13 and T14 retain existing source/receipt integrity, observed resource
  accounting and worker-only Pareto verdict. Independent reproduction is not
  established by the new local measurements.
- T12 remains NOT_MEASURED. A correct implementation requires a frozen
  workload, activity tied to the exact routed netlist and scenario, annotation
  coverage, power integration duration, and (for energy/op) a known original
  operation count. No original workload is invented, and default activity
  estimates are not converted to energy.
- Standalone native RTL only for the local supplement. Bundles need separate
  pinned frontend/tool adapters. Do not score unsupported designs as zero.

New policy files bind the observed executable hashes, reported versions,
optional Liberty sha and explicit coverage host C++ compiler and Make. The
supplement passes pinned CXX and LINK to Verilator make and clears inherited
Make flags. Without explicit compiler pins T05 remains unavailable. A failed
build is not evidence that the original testbench is unsupported. This freezes a separate evaluation environment; it does
not certify the complete EDA dependency closure. For scientific comparison,
reuse the same pinned OSS CAD release and measurement policy across the
cohort. No additional cost/runtime threshold is imposed retrospectively.

## Run from a separate checkout

Keep the original experiment path absolute. The previous grader validates
receipt paths against the **original** checkout; a new checkout is for the
benchmark Python code, not a replacement for the input files.

```sh
BASE="$HOME/Desktop/skillbuilder/0ml/computing"
ACTIVE="$BASE/RTLOpt-framework-f11-f15"
BENCH="$BASE/RTLOpt-benchmark-measurements"
DATASET="$BASE/RTLOpt-dataset-expansion"
BRANCH=research/benchmark-measurements-20261220
git -C "$ACTIVE" fetch origin "$BRANCH"
# One isolated checkout is necessary here while the campaign checkout runs.
# Reuse BENCH if it already exists at the reviewed revision.
git -C "$ACTIVE" worktree add --detach "$BENCH" "origin/$BRANCH"
cd "$BENCH"
export PATH="$HOME/opt/oss-cad-suite/bin:$PATH"

python -m ruff check scripts/benchmark scripts/physical/ppa_report.py tests/test_benchmark_measurements.py
python -m ruff format --check scripts/benchmark/measurements.py scripts/benchmark/grade.py scripts/physical/ppa_report.py tests/test_benchmark_measurements.py
python -m pytest -q tests/test_benchmark_grade.py tests/test_benchmark_measurements.py tests/test_ppa_results_only.py
```

Freeze a separate policy and run the first historical cohort. The optional
Liberty path must point at the existing SHA-pinned SKY130HD file. With no
Liberty, use the same command without `--liberty`; T08 can remain unmeasured.
The coverage compiler is sequential (-j 1) to limit competition with active
campaigns.

```sh
OUT="$DATASET/experiments/benchmark-measurements-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT"
# On macOS the OSS CAD build uses Clang-specific flags; use the selected
# Xcode command-line compiler, not a Homebrew GNU g++.
CXX_PIN="$(xcrun --find clang++)"
MAKE_PIN="$(command -v make)"
python -m scripts.benchmark.measurements freeze --output "$OUT/policy.json" \
  --cxx "$CXX_PIN" --make "$MAKE_PIN"
# If using an existing pinned Liberty, include --liberty /absolute/path/to/the.lib
# in the freeze command instead, before writing the policy (never overwrite).
python -m scripts.benchmark.grade \
  --repo "$ACTIVE" \
  --campaign-root "$ACTIVE/experiments/native-pilot-campaign-20261219T224626Z" \
  --campaign-root "$ACTIVE/experiments/native-expansion-campaign-20261220T012858Z" \
  --expected-campaigns 19 \
  --measurement-policy "$OUT/policy.json" \
  --measurement-dir "$OUT/supplements" \
  --output "$OUT/grades.json"
```

The grader first audits the typed campaign and verifies the recomputed
campaign summary before starting its supplemental EDA. Supplemental
measurements are kept outside the historical checkout and campaign roots,
never injected into original receipts. Completed attempts with verified input
bytes may receive supplemental lint; only simulation-passing candidates get
coverage; mapping additionally requires proof and generic synthesis success.
Missing tools at policy freeze, incompatible tests, missing scenario library
and errors remain visible. Old offline grading works without either option.

After remaining campaigns complete, use a fresh output directory and add
their actual cohort roots (not identity roots). Set expected campaign count
only after reconciling the exact target design list. Preserve all results and
rejection reasons. No raw logs or supplements are to be committed.

## Qualification

The cloud-side regression uses unit fixtures only (not benchmark data).
Live EDA measurements must be tested on the user's pinned installation;
hosted compact physical evidence needs a new worker run on the measurement
branch. Never alter or resume old campaigns with new worker/evaluator code.
Use separately labeled replay or new experiments.

