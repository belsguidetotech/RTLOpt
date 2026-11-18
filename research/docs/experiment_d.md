# Experiment D implementation and operator runbook

Issue: https://github.com/belsguidetotech/RTLOpt/issues/21

The immutable protocol is `configs/experiments/dac_sonnet_glm_generalization_v2.toml`.
The cohort has four designs, three arms, seeds 11/23/37 and 36 independent
slots. Its planned ceilings are 288 model calls, 3,456,000 allocated tokens,
72 paired scoring runs (144 physical implementations), and 194,400 EDA seconds.
These are allocations, not observed costs or results. Experiment A's pilot,
results, workflow and issue #20 are not changed by this workstream.

## Reproduce the no-spend checks

From the repository root using Python 3.14 and the locked environment:

```bash
uv sync --locked --group dev
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync python -m pytest -q
uv run --no-sync python -m research.offline_reference_baselines \
  --repo . --output /private/tmp/dac-d-reference-rebuild
uv run --no-sync python -m research.extended_verification_experiment \
  --repo . --output /private/tmp/dac-d-mutations --timeout 90 --execute
uv run --no-sync python -m research.exp_d_rehearsal \
  --repo . --output-dir /private/tmp/dac-d-rehearsal \
  --reference-root /private/tmp/dac-d-reference-rebuild
```

Use new output directories on each run; existing scientific evidence is never
overwritten. On other platforms use a resolved absolute temporary path.
`exp_d_rehearsal` freezes and resumes four job bundles and reconciles Table V
and eleven SVG/PDF figure pairs. It never dispatches inference or physical work.
The manual `dac-exp-d.yml` workflow defaults to the same no-spend mode and
installs checksum-pinned OSS CAD, including EQY. It is separate from A's workflow.

Local validation on November 17, 2026 passed Ruff, formatting, and **561 pytest
tests plus 15 subtests**. Fresh golden compilation/simulation/Yosys passed for
all four designs. The 32-case mutation controls observed available-check
detection for 29 of 30 injected faults; the remaining faulty control passed
simulation. EQY was unavailable, so zero local formal proof attempts are claimed.
These controls are not independent D optimization trials. The complete rehearsal
has 36 planned slots, zero executed D trials, zero model calls and zero remote
physical dispatches. Its success rates, routed metrics and measured costs remain
unavailable. Generated receipts, Table V and figures are retained under
`research/results/dac_exp_d/`.

The frozen protocol SHA-256 is
`93db23a65127cabd88cf58ce66bf43dc35b47e1e44a693e4f2d1e8707fadd02c`;
the current frozen input fingerprint is
`1e7436597e01ab7adcd3cd0e6fc9a2a9c5ac45f22db0e047768c2013106df660`.

## Reference evidence and physical readiness

The retrieved reference artifact belongs to successful workflow run
[44145473400](https://github.com/belsguidetotech/RTLOpt/actions/runs/44145473400),
source `b9b71e513093ef122f73dbcbaf7766aa48dbfe60`.
Artifact `14357450044`, `dac-sonnet-glm-four-golden-reference-baselines`, has ZIP
SHA-256 `fcff39008425fa3a9e6e6ebda93f1646b2d1c56ca2b7db50935f9b3aaf4a7cd5`.
It currently expires December 17, 2026; preserve a reviewed copy before then.

| Design | Baseline report SHA-256 |
| --- | --- |
| Counter12 | `f02e80b68b6682da46945e4cb98df4886d105cee813830d3dd7f2882d22fda9d` |
| MAC | `033b6e6fa815858bf714924e10f27edb1075efeadc03a82dfb71714c64f37732` |
| ALU64 | `e2292d7a0629012f7bf958a91062b17e20ed5dec321a1f00a0230ffe3b22d72b` |
| FSM | `64d2bcd6663bcd1f4c9fffd2179b527fa5ea1b3de26b9667e1eacfdf80836f47` |

All four reports pass the strict current design/source/manifest/RTL/testbench
hash checks and compilation, self-checking simulation and generic synthesis
evidence checks. They contain **no routed PPA**. Human approval of these hashes
is still required for live admission. They are reference reports, not D trials.

For each candidate, the independent verifier requires compilation, unchanged
self-checking simulation, EQY proof and Yosys synthesis before physical scoring.
The paired ORFS adapter binds its verification receipt to the design contract,
golden/candidate hashes, physical configuration, SDC and profile. It then rebuilds
both baseline and candidate under the same pinned ORFS source, container, corner,
Liberty digest and implementation endpoint. ALU64 uses the existing combinational
profile; sequential designs retain their clock/reset contracts. Estimated power
is labeled by its analysis basis; no energy per operation is inferred.

## Live blockers and required authorization

No D inference or remote physical execution has been authorized. The local host
has Icarus, Yosys and gh, but lacks EQY and OpenROAD. The paired remote container
and actual provider availability have not been exercised by this no-spend run.

Before live dispatch, an operator must approve nonsecret JSON with:

- `authorization.experiment_id = "dac-sonnet46-glm53-four-design-v2"` and the
  exact frozen `input_fingerprint_sha256` from rehearsal manifests.
- Explicit `inference`, `remote_physical`, `candidate_publication` permissions;
  verified `pricing_verified`, `providers_verified`, `github_secrets_verified`.
- A separate D `max_inference_usd` covering the conservative allocation bound;
  actual input/output token rates for both role models in `pricing`.
- `max_paired_physical_runs` covering 72 pairs and an approved finite
  `max_remote_physical_usd`. These are authorization ceilings, not measured spend.
- `execution.github_repo = "belsguidetotech/RTLOpt"` and an approved existing
  `physical/...` branch with publication and Actions dispatch permission.
- For each design, a reviewed `baseline_report` checkout-relative path and
  `baseline_sha256`; the workflow extracts official reports below
  `.dac-exp-d/baselines/reference/` (check the archive layout before approval).
- Available Actions secrets `RTLOPT_LLM_API_KEY` and
  `RTLOPT_LEARNER_API_KEY` (or the explicitly configured OpenRouter fallback).
  Keys are never included in the authorization JSON or scientific ledger.

Validate through `research.live_resource_config` before dispatch. Then manually
run **DAC Experiment D (isolated per-design, manual only)** from the reviewed
source branch with `execute=true` and the approved JSON. The new workflow must
first be registered on the default branch through the reviewed merge; this PR
does not dispatch it. This launches four
separate bounded jobs, serialized because publication uses one approved physical
branch. Each job has a 350-minute limit; if its nine trials need more time,
resume its retained receipts in another job rather than extending the study's
budgets. Do not dispatch the shared A/live workflow for D.

## Sequential 36-trial live workflow (independent from baseline CI)

Use `.github/workflows/dac-exp-d-sequential.yml` for paid Study D, **not**
`RTL Baseline CI` and not the earlier `dac-exp-d.yml` retry workflow.
The new job copies the same checksum-pinned Linux OSS CAD Suite bootstrap and
retrieves the same reviewed golden baselines. It serializes the four design jobs
(`max-parallel: 1`, `fail-fast: true`). Each job freezes the **whole original
36-trial plan** but executes only its own nine trials, one after another. Within
a design, the next trial starts only after the previous trial is
`confirmatory_eligible`, has audited tokens and a provider-reported USD cost.
An inference HTTP 404 or unknown usage stops subsequent paid trial dispatches,
rather than generating 36 unusable records. The workflow retains progress CSV,
per-trial JSON, hash-chained receipts and failed evidence as Actions artifacts.

The new workflow uses separate `dac-exp-d-sequential-live-<design>` artifact
names. Fresh launch is refused if an earlier sequential bundle exists; reruns
must supply `resume_run_id` for an exact matching source revision and recover
the previous ledgers. Before the *first* fresh launch, if the original
`dac-exp-d-live-<design>` artifacts exist, supply `supersedes_run_id` for
the **completed old workflow run**. The runner verifies that run's frozen input
fingerprint and that its selected design has **zero confirmatory-eligible trial
receipts**. Old artifacts are not deleted or relabeled as valid data. Do not
supply an unrelated run ID or silently repeat successful old results.

For a first live launch after merging the workflow into `main`:

```bash
gh run list --repo belsguidetotech/RTLOpt --workflow dac-exp-d.yml --limit 10
# Identify the earlier failed live run ID that produced the 404 artifacts.
OLD_FAILED_RUN=REPLACE_WITH_VERIFIED_RUN_ID
gh workflow run dac-exp-d-sequential.yml \
  --repo belsguidetotech/RTLOpt --ref main \
  -f execute=true \
  -f authorization_json="$(cat d-authorization.json)" \
  -f supersedes_run_id="$OLD_FAILED_RUN"
```

The authorization JSON must use independently verified **real** pricing,
`budget_mode="per_design_guard"`, and a deliberately approved positive
`max_inference_usd`. The existing guard allocates one quarter to each design
($2.50 each for $10 total). It reserves cost before every inference request,
releasing unused reservation only for provider-reported actual charges.
Unknown charges stay reserved. This limits *newly dispatched model requests*,
not any unknown external charges from the superseded run or remotely billed
physical resources. **A $10 cap cannot guarantee 36 successful trials:** a
design stops if its quarter is exhausted. An operator must explicitly approve
any higher ceiling; the workflow does not raise one silently.

The original workflow, preregistered treatment arms, seeds, and paired PPA
measurement protocol are unchanged.

## One-trial canary followed by exact-source continuation

Before committing the full 36-trial live run, use the **same**
`.github/workflows/dac-exp-d-sequential.yml` with `canary_only=true`.
This executes **only the Counter12 local_feedback trial at seed 11** and dry-freezes the other
three design bundles without paying for their model calls. The canary's success
requires audited Claude and GLM usage/cost **and at least one real paired
physical PPA scoring run**; a generation without verified physical scoring is not proof
of the full EDA path. Failed canaries retain their evidence and never silently
retry uncertain inference or physical effects.

After reviewing the canary, continue by using `resume_run_id` and the same
workflow source SHA (do not merge code changes between canary and resume).
The continued run restores the immutable artifacts and spends against the
original guarded per-design ledgers. Do **not** set both `resume_run_id`
and `supersedes_run_id` on continuation.

```bash
# Only after the supersession verifier PR has merged and authorization is reviewed.
gh workflow run dac-exp-d-sequential.yml \
  --repo belsguidetotech/RTLOpt --ref main \
  -f execute=true -f canary_only=true \
  -f authorization_json="$(cat d-authorization.json)" \
  -f supersedes_run_id=44215898752

# Inspect the completed canary's actual run ID and artifacts before continuing.
gh run list --repo belsguidetotech/RTLOpt \
  --workflow dac-exp-d-sequential.yml --limit 3

# Once the local-feedback Counter12 trial has independently verified
# Designer -> evaluation -> paired PPA evidence and audited cost:
CANARY_RUN=REPLACE_WITH_VERIFIED_CANARY_RUN_ID
gh workflow run dac-exp-d-sequential.yml \
  --repo belsguidetotech/RTLOpt --ref main \
  -f execute=true -f canary_only=false \
  -f authorization_json="$(cat d-authorization.json)" \
  -f resume_run_id="$CANARY_RUN"
```

If the canary fails, **do not** launch the full cohort. Inspect the failed
trial's model error and physical receipts, reconcile any ambiguous paid
effects, and correct the root cause before any further inference.

## $10 incremental admission with published model prices

For an explicitly approved $10 inference budget and **zero separately billed**
physical execution cost, the `authorization` object can specify
`"budget_mode": "per_design_guard"`. Keep actual, independently verified
provider input and output prices in `pricing`; these are also OpenRouter
provider `max_price` ceilings and must not be replaced with $0.01 placeholders.

The four serialized design jobs each receive a non-transferable quarter
of the maximum inference spend ($2.50 if authorized at $10). Every new
model request reserves worst-case estimated input/output charges at the
approved rates before dispatch. Only a valid provider-reported actual USD
cost releases unused reservation. Unknown, interrupted and failed requests
retain the entire reservation, and a design stops before its fixed share
is exceeded. If actual provider billing differs from those upper-bound
rates, external billing still needs reconciliation; this application
cannot control provider billing outside of its HTTP requests.

The full-cohort conservative token allocation may be larger than $10;
incremental admission does **not** promise all 36 trials will complete.
Budget-exhausted trials remain incomplete and must be reported as such.
Do not use this option if physical PPA incurs separate charges, or if
the chosen OpenRouter provider route charges more than the verified
per-million-token maxima. Candidate publication, trial identity, physical
scoring permissions and frozen preregistration rules remain unchanged.

## Optional fixed-price contract admission (no estimate bypass)

The separate D authorization can use a **binding provider/operator contract** for a
guaranteed *maximum* all-inclusive cost per independent trial instead of the
conservative token-allocation bound. This mode is not enabled by default.

To enable it, add these fields to the nonsecret `authorization` JSON alongside
the existing required permissions, provider-price verification and cap fields:

```json
{
  "max_inference_usd": 10.0,
  "max_remote_physical_usd": 0.0,
  "max_total_usd": 10.0,
  "contractual_all_inclusive_max_usd_per_trial": 0.03,
  "contractual_price_verified": true,
  "contract_includes_inference_retries_and_physical": true
}
```

This is valid **only** if the operator has actually verified an enforceable
price ceiling covering **all** model requests, retries, Learner calls, and
paired physical implementations for every trial, including unexpected failures.
The example does *not* establish that the selected OpenRouter or GitHub services
offer such a guarantee. In particular, an observed $0.03 invoice or an average
cost is **not** a binding per-trial maximum. If the remote physical allowance
is $0, physical scoring must truly have no separately billable charges.
The admission checks require both each individual cap and the all-in cohort
maximum to remain within the approved $10 total.

This is contract-based admission, **not** a software-side global billing
ledger or a way to cap third-party provider charges. Without an enforceable
all-inclusive price contract (or an independently tested cross-job spending
controller), leave the contract fields absent and retain the conservative
token-allocation guard. The frozen experiment plan and its task budgets do not
change.

## Recovery and reconciliation

Paid operations reserve budget and append an intent before dispatch. A completed
stage is reused only when its immutable receipts and artifact hashes validate.
An ambiguous model response is never automatically requested again. Physical
recovery requires the saved remote run ID and published SHA; missing dispatch
receipts require operator reconciliation. A stale execution lock also requires
explicit reconciliation. Runtime resource changes invalidate resume.

Supply `resume_run_id` for reruns. The workflow restores each design's previous
bundle at its original checkout path and verifies the source SHA before calling
`--resume`. A fresh live dispatch refuses existing live artifacts. If artifacts
expired, a runner disappeared before upload, or a dispatch run ID is missing,
recover authoritative evidence manually before execution. Do not reset ledgers
or rerun uncertain stages. Bundle retention is 90 days; archive them durably.

The collector requires exactly one assigned-design bundle for each design,
common source and preregistration, valid ledgers and hash-bound receipts. It
rejects cross-design execution, duplicate trial identities, reused physical
run IDs, mutated projections, locks and historical/synthetic observations.
Restore bundles at their recorded absolute paths; relocation is not silently
accepted. Restore the common reviewed baselines at
`.dac-exp-d/baselines/reference/` too: completed evaluation receipts refer to
those bytes. The workflow's final job restores those paths and runs:

```bash
uv run --no-sync python -m research.generalization_evidence \
  --schedule .dac-exp-d/counter_12/results/manifests/pilot_schedule.json \
  --bundle counter_12=.dac-exp-d/counter_12/results \
  --bundle rtlopt_mac=.dac-exp-d/rtlopt_mac/results \
  --bundle rtlopt_alu64=.dac-exp-d/rtlopt_alu64/results \
  --bundle rtlopt_fsm=.dac-exp-d/rtlopt_fsm/results \
  --output-dir .dac-exp-d/reconciled
```

Table V counts only audited completed independent trials in success@K. Blocked
and unfinished slots remain explicit and excluded. Candidate distributions,
physical trajectories, tokens, available provider charges and walltime retain
their source bindings. Missing cost/physical evidence stays unavailable. Three
historical MAC/ALU64 comparisons remain illustrative and are excluded from D.
Do not merge D until Experiment A schemas have been reconciled and review passes.
