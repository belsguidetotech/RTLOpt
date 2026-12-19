# RTLRecipe original-source expansion v1

## Admission and evidence

This package targets the already committed `physical/rtllm-native-pilot-20261219` branch. It does not change the F01–F15 gates, make a new oracle, change an original design, upload PPA artifacts, reinstall tools, or run inference automatically. Source files are reused from the two completed intake experiment directories; the patch has a hash-locked registry and generates separately identified infrastructure. The existing pilot manifests remain intact.

| Cohort | Baseline pass | Failed | Newly prepared identity attempts | Physical review hold |
| --- | ---: | ---: | ---: | ---: |
| Five existing pilots | 5 | 0 | 0 | 0 |
| Additional 44 | 37 | 7 | 33 | 4 |
| Total | 42 | 7 | 33 | 4 |

The 33 are candidates for identity qualification, not physically qualified RTL.
The four native passes held for physical review are `freq_div`, `freq_divbyfrac`,
`freq_divbyodd` (generated-clock output semantics cannot use the current
single-clock profile), and `square_wave` (sequential power-on initialization
without an ASIC reset guarantee). The package stages their original files,
manifest and byte-identical candidate, but intentionally provides no runnable
physical pins. It does not label their physical tests as passed.

All seven native failures remain in the registry. No failed or held design is
emitted by the identity or campaign dispatcher. The source locks include
upstream Git object IDs, SHA-256, original testbench/specification and any
runtime data. Original RTLLM licensing and original Secworks licensing
accompany the copied data. `ROM` has only four specified ROM entries;
qualification cannot claim unspecified address contents.

Runtime vectors for ALU, Booth multiplier, calendar and signal generator are
copied byte-for-byte into isolated simulation working directories, verified before
and after use. Existing name adapters are reused unchanged. Secworks AES and SHA256
use the existing multi-file bundle and physical export/roundtrip proof interface
with the top RTL file editable and all other RTL, original testbench and README
fixed. An exact original native success case count (20 AES/5 SHA256) is required.
The new bundle uses Verilator/Slang, so earlier Icarus native qualification alone
does not prove its new path. Each must pass the hosted identity gates.

The 33 SDCs and ORFS configurations are **research scenarios**, not upstream
constraints. Default clock/virtual IO budget is 40 ns, with a few more generous
budgets for longer paths and larger designs. Floorplans and IO budgets are initial
choices, not measured values. Do not change a scenario between baseline and
candidate. Report the actual post-route qualification, including failures. Tighten
or revise a failed scenario only with a versioned, explicitly reviewed lock and
rerun both sides; never weaken correctness gates.

## 1–3. Apply, stage and regression test

Do not switch/edit the checkout while the five current autonomous campaigns are
using it. Finish those processes or use an existing idle checkout already synced
to this pilot commit. Do not create a new worktree. Preserve any dirty changes.
From a clean existing checkout:

```sh
git status --short
git fetch origin
git switch -c physical/rtllm-native-expansion-20261219 origin/physical/rtllm-native-pilot-20261219
PATCH="$HOME/Downloads/rtlrecipe-native-expansion-physical/native-expansion-physical.patch"
git apply --check "$PATCH" && git apply "$PATCH"

BASE="$HOME/Desktop/skillbuilder/0ml/computing"
DATASET="$BASE/RTLOpt-dataset-expansion"
PRIORITY="$DATASET/experiments/native-expansion-priority-20261219T225449Z"
REMAINDER="$DATASET/experiments/native-expansion-remainder-20261219T225520Z"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
python -m scripts.benchmark.native_expansion stage \
  --priority-dir "$PRIORITY" --remainder-dir "$REMAINDER" \
  --evidence "$DATASET/experiments/native-expansion-stage-$STAMP/receipt_index.json"
python -m scripts.benchmark.native_expansion validate

python -m ruff check --fix rtlbaseline/native_expansion.py rtlbaseline/native_pilot.py \
  rtlbaseline/stages/simulation.py agents/physical_automation.py \
  scripts/benchmark/native_expansion.py tests/test_native_expansion.py tests/test_physical_automation.py
python -m ruff format rtlbaseline/native_expansion.py rtlbaseline/native_pilot.py \
  rtlbaseline/stages/simulation.py agents/physical_automation.py \
  scripts/benchmark/native_expansion.py tests/test_native_expansion.py tests/test_physical_automation.py
python -m pytest -q tests/test_native_expansion.py tests/test_native_pilot.py tests/test_physical_automation.py
python -m pytest -q
git diff --check
```

The stage command checks both 18/26-design summary membership, every reported
source/report path, exact frozen file digests, baseline manifest/spec/RTL/testbench
digests, stage statuses, and successful testbench marker receipts, then runs the
existing physical contract validator. It will stop on mismatch rather than
reconstruct data. Do not run whitespace cleanup on original assets or the lock.
Tests of marker handling and fixture receipt integrity are software regressions,
not newly generated benchmark verification data.

## 4. Commit staged sources and physical identity infrastructure

The identity file is copied byte-for-byte from the original editable source. No
generated RTL baseline or testbench is committed. Review the explicit paths below.
Only commit sources and infrastructure, not raw local qualification reports or
physical results. The following Git path list is derived from the new registry.

```sh
git add rtlbaseline/native_expansion.py rtlbaseline/native_pilot.py \
  rtlbaseline/stages/simulation.py agents/physical_automation.py \
  scripts/benchmark/native_expansion.py tests/test_native_expansion.py tests/test_physical_automation.py \
  docs/RTLLM_NATIVE_EXPANSION.md datasets/rtlrecipe_v1
python - <<'PY'
import json
import subprocess
from pathlib import Path
d = json.loads(Path("datasets/rtlrecipe_v1/source-lock.json").read_text())
names = sorted({n for r in d["designs"] if r["cohort"] != "original-pilot" for n in r["frozen"]})
subprocess.run(["git", "add", "-f", "--pathspec-from-file=-", "--pathspec-file-nul"],
               input=("\0".join(names) + "\0").encode(), check=True)
PY
git diff --cached --stat
git commit -m "Register original RTLRecipe expansion and identity physical scenarios"
BRANCH="$(git branch --show-current)"
git push -u origin "$BRANCH"
```

Wait for CI. Do not proceed if the regression suite or CI fails.

## 5. Hosted identity qualification (no Designer or Learner)

```sh
IDENTITY="$DATASET/experiments/native-expansion-identity-$STAMP"
python -m scripts.benchmark.native_expansion identity \
  --branch "$BRANCH" --identity-dir "$IDENTITY" --level L1
python -m scripts.benchmark.native_expansion identity \
  --branch "$BRANCH" --identity-dir "$IDENTITY" --level L1 --execute --jobs 3
python -m scripts.benchmark.native_expansion identity \
  --branch "$BRANCH" --identity-dir "$IDENTITY" --level L2 --execute --jobs 3
python -m scripts.benchmark.native_expansion identity \
  --branch "$BRANCH" --identity-dir "$IDENTITY" --level L3 --execute --jobs 2
```

Each process uses `scripts.physical.ppa_report run` (same artifact-free workflow)
and validates the run ID, branch/commit, manifest, pins, candidate SHA, formal
and native gates, and worker result marker. All actual raw reports remain local.
A static validation or green workflow alone is not sufficient evidence. For a
successful identity the baseline/candidate inputs must be exactly identical;
any observed PPA delta is a calibration observation, not optimization.

If a dispatch succeeds without returning a run ID, **do not redispatch blindly**.
Get the exact run ID from Actions and adopt it:

```sh
gh run list --repo belsguidetotech/RTLOpt --workflow rtlrecipe-candidate-ppa.yml --branch "$BRANCH" --limit 50
python -m scripts.benchmark.native_expansion identity \
  --branch "$BRANCH" --identity-dir "$IDENTITY" --design adder_32bit \
  --run-id ACTUAL_RUN_ID --execute
```

Replace `ACTUAL_RUN_ID` with the actual numeric run ID for that design/commit.
An existing valid identity receipt is skipped; an existing invalid/failed receipt
is retained. For a reviewed new attempt use a separate experiment directory;
do not overwrite previous results. An unqualified design cannot be admitted.

## 6. Autonomous optimization

Use the existing configured remote LLM Designer and Learner; the evaluator remains
deterministic. Do not print API keys. Full campaigns are emitted only for matching
worker-qualified identity receipts. The five original pilots are not selected
again by default. A valid old pilot run on an earlier commit remains historical
evidence; `--include-pilot` would require a matching new-commit identity receipt.

```sh
CAMPAIGN_STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
CAMPAIGN_FILE="/tmp/rtlrecipe-expansion-$CAMPAIGN_STAMP.sh"
python -m scripts.benchmark.native_expansion campaign-commands \
  --branch "$BRANCH" --identity-dir "$IDENTITY" --stamp "$CAMPAIGN_STAMP" \
  --iterations 3 > "$CAMPAIGN_FILE" && bash -e "$CAMPAIGN_FILE"
```

Run a selected design with `--design adder_32bit`, or level with `--level L1`.
Campaign commands use seed 11, fixed three-attempt budget, LLM feedback, explicit
remote model and publication authorization. If no receipt qualifies, command
generation fails without producing a campaign. A failed inference or incomplete
campaign is not counted as an improvement. The existing workflow performs local
formal, functional and synthesis gates before candidate PPA. Worker-validated
gains are not independently replayed physical promotion.

## 7. Collect evidence for the benchmark

```sh
python -m scripts.benchmark.native_expansion collect \
  --branch "$BRANCH" --identity-dir "$IDENTITY" \
  --campaign-dir "experiments/native-expansion-campaign-$CAMPAIGN_STAMP" \
  --output "$DATASET/experiments/native-expansion-collection-$CAMPAIGN_STAMP/summary.json"
```

The collector validates identity records and, when present, existing v2 campaign
results, linked experiment/ledger/evidence hashes and per-attempt deterministic
gate outcomes, LLM reflection status, routed measured summary, and completion.
It does not call an LLM or infer missing grades. The result is an evidence input
to the existing planned 14-task benchmark, not a newly completed scoring engine.
Keep all evidence local, retain failed and missing records as such, and do not
upload PPA artifacts.

## Validation performed for this package

- Seven standalone regression tests passed.
- All 44 source sets were reconstructed from the previously pinned upstream
  files in temporary *test-only* directories; every original/staged byte matched,
  and a deliberately tampered source was rejected.
- All 33 generated SDCs passed the existing hosted-branch static profile validator.
- The changed repository interfaces were compared against the actual pilot branch.
- Actual native qualification receipts, full repository regression tests, RTL
  execution, OpenSTA, hosted PPA and autonomous experiments must be run/verified
  in the user's checkout. No new such results are claimed by this package.
