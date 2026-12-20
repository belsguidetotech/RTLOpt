# RTLRecipe benchmark v1 — 14 tasks / 8 families

Recovered from the original RTLRecipe research draft: design understanding and
validation; RTL quality and repair; functional verification; formal verification;
synthesis optimization; timing and physical optimization; power and energy
optimization; design-space exploration. This is an **offline receipt-grading
prototype**, not a new evaluation oracle or a production sign-off assertion.
The evaluator and all grading are deterministic. Designer and Learner still
use the existing LLM workflow; this grader never calls either agent or EDA.

| ID | Task | Deterministic evidence and v1 status |
|---|---|---|
| T01 | Specification, interface, constraint, provenance integrity | Original lock, scenario pins, candidate input validation; verifies consistency, not spec completeness |
| T02 | Compilation and elaboration | Existing compilation receipt |
| T03 | Lint and code quality | Missing; add pinned Verilator lint and separate diagnostics; compilation is not lint |
| T04 | Functional simulation | Original native oracle PASS/FAIL; never regenerate vectors or tests |
| T05 | Assertions and coverage | Missing unless a supported upstream assertion/coverage receipt exists; never invent coverage from a success marker |
| T06 | Formal equivalence | Existing formal status, engine/proof method; PROVED distinct from timeout, error, FAIL, INCONCLUSIVE |
| T07 | Synthesis feasibility | Generic synthesis receipt |
| T08 | Technology-mapped area | Comparable mapped_standard_cell_area_um2 if available (method/lib/settings-bound); not generic cell count or routed area |
| T09 | Static timing analysis | Post-route measured setup/hold or exact profile-specific slack; candidate nonnegative slack check; worker-qualified only |
| T10 | Physical implementation and design-rule checks | Partial: worker routed area/physical receipt; explicit DRC/route-violation counts missing from current compact report |
| T11 | Power estimation | Comparable default-activity mW; method and units preserved |
| T12 | Activity-based energy | NOT_MEASURED in current worker schema; needs frozen workload/activity model, operation count, energy unit and tool/power reference |
| T13 | Runtime and resource budget | Attempt budget, observed campaign wall runtime, recorded Designer/Learner usage, cost and latency where present; no undocumented cost limit |
| T14 | Verified Pareto improvement | Existing worker classifier; strict better/no regression on exact profile; timing closure and independent promotion separately reported |

## Usage

Read local historical evidence without rerunning or modifying any design.
The recorded absolute paths must still resolve in the original checkout.
Use a clean review checkout/branch only when it is safe to switch; do not switch
a worktree running campaigns. The grade output must be new and local.

```sh
BASE="$HOME/Desktop/skillbuilder/0ml/computing"
cd "$BASE/RTLOpt-framework-f11-f15"
OUT="$BASE/RTLOpt-dataset-expansion/experiments/benchmark-v1-$(date -u +%Y%m%dT%H%M%SZ)"
python -m scripts.benchmark.grade \
  --campaign-root experiments/native-pilot-campaign-20261219T224626Z \
  --campaign-root experiments/native-expansion-campaign-20261220T012858Z \
  --output "$OUT/grades.json"
```

Each root is the cohort folder containing design/campaign/result.json. After
L2 completes, pass its cohort roots in additional `--campaign-root` arguments.
The command never changes the historical runtime SHA or harvests identity
runs as autonomous candidates. It checks typed result/settings/ledger,
frozen original source and scenario using existing validators; evidence refs,
candidate bytes, feedback chain and worker result bindings; then recomputes the
existing Pareto summary. Rejected rows are visible, and command exits nonzero
if any row is rejected or none found. Do not conceal a rejected receipt by
regenerating its data. Historical path relocation is currently unsupported.

Grades are a vector of task statuses and values, not an arbitrary weighted
scalar. A failing/unknown correctness gate cannot earn a routed improvement
grade. No measurement does not mean zero or optimization failure. For T14
report the worker-measured verdict separately from timing closure and
independent promotion; the existing classifier is preserved unchanged.
A completed campaign is not synonymous with a successful optimization.
T08 remains unmeasured for campaigns that did not run Liberty mapping.
T13 partial metrics count only recorded calls, not guaranteed complete billing.
A native spec may not state all verification obligations; T01 is input
integrity, not a rating of human semantics.

## Implementation follow-up

1. Add tool receipt adapters for pinned lint; native upstream assertion
   results/coverage where present; Liberty mapping; explicit DRC and final
   unconstrained-endpoint counts; activity-based energy. Record tool/version,
   method, scenario hash, units, status and provenance for each. Missing
   upstream assertion/workload data remains unavailable. Generated
   infrastructure is not an original oracle.
2. Validate the offline collector using actual local campaign trees, then
   run the complete repository regression suite. Exercise bad hashes,
   mixed commit receipts, unsupported profile, fail/unknown/no measurement,
   malformed metrics, duplicate attempts, zero baselines and missing usage.
3. Publish only derived aggregate benchmark summaries to the research log
   and website; no raw PPA artifacts, local paths, LLM prompts/credentials
   or model-generated verification inputs. Use design-level and candidate-level
   denominators separately, including all failed, skipped and held designs.
4. Freeze the rubric before comparing model variants; any repeatability
   tolerance or objective threshold change is a new version/cohort.
