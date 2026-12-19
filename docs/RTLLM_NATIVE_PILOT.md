# RTLRecipe — five-design original RTLLM v2.1 pilot

Target revision: integrated RTLOpt main 0f55e6834e331f231e5805d919ceda0a9671e4cf (PR #52).
RTLLM upstream: hkust-zhiyao/RTLLM, commit 51ed553d0ffd32797a1a0a13e051656bf302c81f.

This package uses the already qualified staged data rather than downloading or preparing new data.
It copies the original RTL, specification and self-checking testbench exactly. The reviewed name
adapters and include-only entries in three designs are infrastructure, not source oracles.
The source-lock stores upstream path, commit, SHA-256, Git blob and the infrastructure hashes.
The native baseline receipt's exact hashes, original source provenance, success marker and all
three stage statuses are checked before any copying. Existing files with different bytes abort.
No evaluation datum, expectation, stimulus, design description or candidate is synthesized here.
Identity candidates are byte-for-byte copies for physical calibration, never optimization victories.

| Design | Scenario | Clock period | Floorplan die (um) | Caveat |
|---|---|---:|---|---|
| adder_bcd | combinational virtual I/O | 40 ns | 100 x 100 | No sequential Fmax or hold metric |
| counter_12 | existing single clock | 10 ns | 70 x 70 | Existing config/SDC/pins unchanged |
| edge_detect | single clock | 10 ns | 70 x 70 | Original asynchronous reset preserved |
| right_shifter | single clock | 10 ns | 70 x 70 | RTL initial state not a guaranteed ASIC power-up state |
| serial2parallel | single clock | 10 ns | 100 x 100 | Original asynchronous reset preserved |

SDCs/ORFS configs are separately authored research infrastructure, not original dataset constraints.
The original source and oracle are held fixed. Both sides of a paired run use identical settings,
including the pinned SKY130HD corner, ORFS revision, image, Liberty and timing scenario.
They require actual hosted routing and STA; static checks are not physical qualification.
The right shifter has an RTL initial assignment and no reset; any routed measurements
are characterization estimates, not proof of correct silicon startup. Do not change the RTL
or oracle to hide this limitation. For all five, RTL formal equivalence is not mapped-netlist
formal equivalence, and estimated default-activity power is not hardware energy measurement.
The candidate workflow's compilation, original testbench, EQY, generic synthesis and routed
PPA gates remain mandatory. No PPA artifact upload is introduced.

## Stage and test in the existing integration worktree

From the repository checkout on a clean branch based on merged main:

```sh
git apply --check "$HOME/Downloads/rtlrecipe-native-pilot-physical/native-pilot-physical.patch"
git apply "$HOME/Downloads/rtlrecipe-native-pilot-physical/native-pilot-physical.patch"

BASE="$HOME/Desktop/skillbuilder/0ml/computing"
QUAL="$BASE/RTLOpt-dataset-expansion/experiments/native-pilot-20261219T221559Z"
python -m scripts.benchmark.native_pilot stage --qualification-dir "$QUAL"
python -m scripts.benchmark.native_pilot validate
python -m ruff check --fix rtlbaseline/native_pilot.py scripts/benchmark/native_pilot.py tests/test_native_pilot.py rtlbaseline/stages/simulation.py scripts/physical/verify_candidate.py agents/run_campaign.py agents/physical_automation.py tests/test_physical_automation.py
python -m ruff format rtlbaseline/native_pilot.py scripts/benchmark/native_pilot.py tests/test_native_pilot.py rtlbaseline/stages/simulation.py scripts/physical/verify_candidate.py agents/run_campaign.py agents/physical_automation.py tests/test_physical_automation.py
python -m pytest -q tests/test_native_pilot.py
python -m pytest -q
git diff --check
```

Do not run whitespace-cleanup tools on upstream files; their exact Git blob identities matter.
Static pass means source lock, manifests, markers, candidate byte identity and physical configuration
are consistent. The test uses a mocked simulator output for the mixed success/failure marker
regression. It does not create an evaluation oracle.

## Commit and hosted identity runs

Stage the named patch files and staged source copies only. Review and commit, then push the
dedicated branch (no results folders, API credentials, reports or PPA artifacts).

```sh
git add agents/run_campaign.py agents/physical_automation.py \
  rtlbaseline/native_pilot.py rtlbaseline/stages/simulation.py \
  scripts/benchmark/native_pilot.py scripts/physical/verify_candidate.py \
  tests/test_native_pilot.py tests/test_physical_automation.py docs/RTLLM_NATIVE_PILOT.md \
  datasets/rtllm_native_pilot_v1 \
  benchmarks/open_source/rtllm_v21 \
  benchmarks/open_source/rtllm/counter_12/design_native_pilot_v1.toml \
  benchmarks/open_source/rtllm/counter_12/name_adapter.v \
  benchmarks/open_source/rtllm/counter_12/oracle_entry.v \
  configs/toolchains/rtllm_v21_*_orfs.toml physical/openroad/rtllm_v21_*
git add -f physical/candidates/native_pilot
git diff --cached --stat
git commit -m "Qualify original RTLLM v2.1 native pilot inputs and physical scenarios"
BRANCH="$(git branch --show-current)"
git push -u origin "$BRANCH"
python -m scripts.benchmark.native_pilot identity --branch "$BRANCH" --dispatch
gh run list --repo belsguidetotech/RTLOpt --workflow rtlrecipe-candidate-ppa.yml --branch "$BRANCH" --limit 10
```

The dispatcher checks that remote branch HEAD equals local HEAD, exact frozen inputs are tracked,
and all five identity candidates equal gold. It uses the existing workflow with exact manifest,
pins, testbench top and success marker. A dispatch only starts the run; completion must be checked.
For each run inspect the verification gates, paired PPA report, selected commit and design ID.
A successful workflow may report no gain; identity is a calibration, not improvement.
Record actual routed results, setup/hold violations if any, and comparison status. A failed or
incomplete physical run remains unqualified; do not substitute generic cell counts or zero.

## Full autonomous optimization after routed identity qualification

Using the same committed checkout and existing configured Designer/Learner endpoint:

```sh
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
python -m scripts.benchmark.native_pilot campaign-commands --stamp "$STAMP" --iterations 3
```

The command prints five separately executable invocations of the integrated campaign runner.
Run only qualified designs, with an equal fixed budget (three attempts and seed 11).
Use `--design adder_bcd` or other individual names to print selected commands.
The new local baseline is automatically rebuilt against the committed manifest, because the
earlier receipt names a different absolute staging path; no upstream data are regenerated.
The five campaigns use distinct physical/ publication branches and unique experiment paths.
They authorize configured remote Designer and Learner inference explicitly, and use deterministic
tools for evaluation and grading. Only functionally passing, formally proved candidates may reach
the routed comparison. A run with no eligible improvement must remain a reported negative result.
Do not publish PPA artifacts. Keep raw local evidence and the reports obtained from worker output.
