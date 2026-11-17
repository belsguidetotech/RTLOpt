# DAC prospective Sonnet 4.6 / GLM 5.3 research cohort

This directory is a **new study**, not a rewrite of frozen PR #17 or #18. PR #19 keeps the historical artifacts and the prospective evidence strictly separate.

## Pinned agents

- Designer: `anthropic/claude-sonnet-4.6`, OpenRouter provider `amazon-bedrock/global`, temperature 0, seed **not sent**, output limit 8192, hypothesis limit 2048, timeout 300 s.
- Learner: `z-ai/glm-5.3`, provider `wafer/us`, seed request 11/23/37 as selected, reflection output limit 2048, timeout 300 s.
- OpenRouter credentials are runtime-only GitHub secrets. No credentials may be included in versioned plans, results, or authorization JSON.
- Each call gets a role, model ID, allocated tokens, returned usage, source hashes, and a hash-bound receipt; hosted model revisions cannot be attested as fixed weights.

## Prospective primary experiments

| ID | Cohort | Independent trial slots | Results status |
|---|---|---:|---|
| A | Counter12, three arms, seed 11 | 3 | Live optimization outcomes unobserved until manual execution |
| B | 5 restart/evidence fault scenarios x 2 strategies x 3 reps | 30 local-EDA cases | GitHub Actions does execute real Icarus/Yosys; *not* remote physical recovery |
| C | 8 RTL cases x 14-check taxonomy | 112 check states | Local screening executed; separate pinned-EQY audit attempts more real formal checks |
| D | Counter12, MAC, ALU64, FSM x 3 arms x 3 seeds | 36 | Live optimization outcomes unobserved until manual execution |

In A and D, all arms have 2 candidate attempts, up to 2 paired PPA scoring runs, 8 shared model-call allocations, 96,000 conservatively allocated tokens, and 5,400 s reserved EDA stage time per independent trial. These are *limits*, not costs or measurements. Solo and local arms cannot see physical feedback before the subsequent Designer action. The local arm may see GLM reflection using local proof only; the physical arm may see GLM reflection after routed evidence. The LLM does not set formal or PPA labels.

Study D's 36 trial slots yield up to 72 scored pairs (144 baseline+candidate physical implementations), and up to 288 model calls. The three-trial pilot is a separate exploratory cohort; do not double-count its outcomes in D.

## GitHub Actions

- `.github/workflows/dac-sonnet-glm-evidence.yml`: automatic on this PR branch; **no paid model calls**. Exports new schedules, readiness reasons, Tables I–V with missing values preserved, the original synthetic recovery controls, **real local-EDA recovery** (Table IIIb), local mutation coverage, and two DOT-rendered PDF/SVG research diagrams. Separately verifies the SHA-bound MAC/ALU64 run artifacts and renders a measured case-study SVG/CSV. Separately downloads checksum-pinned OSS CAD Suite to attempt EQY formal equivalence on the eight mutation cases.
- `.github/workflows/dac-sonnet-glm-live.yml`: **manual workflow_dispatch only**; requires boolean approval, explicit nonsecret JSON for baselines/sha256, role-specific prices, approved USD cap, and the already existing publication branch. Runs after CI/review and GitHub secrets are configured. Records partial/error outcomes; it will not mark blocked runs as successful.

The manual workflow becomes available from the default branch after PR merge. GitHub secret variables supported are `RTLOPT_LLM_API_KEY` and `RTLOPT_LEARNER_API_KEY` (fallback `OPENROUTER_API_KEY` for both). These are **GitHub Actions secrets**, not a local shell export.

For a manual run, submit `cohort=pilot` first. `authorization_json` must use this shape, with **operator-verified** values instead of placeholders:

```json
{
  "authorization": {
    "inference": true,
    "remote_physical": true,
    "candidate_publication": true,
    "max_inference_usd": "<approved numeric cap>"
  },
  "execution": {
    "github_repo": "belsguidetotech/RTLOpt",
    "physical_branch": "physical/<previously created approved branch>"
  },
  "pricing": {
    "input_usd_per_million": "<Sonnet verified number>",
    "output_usd_per_million": "<Sonnet verified number>",
    "learner_input_usd_per_million": "<GLM verified number>",
    "learner_output_usd_per_million": "<GLM verified number>"
  },
  "benchmarks": {
    "counter_12": {
      "baseline_report": "<reviewed report inside checkout>",
      "baseline_sha256": "<actual 64-character hash>"
    }
  }
}
```

Placeholders are **invalid** by design: the workflow will block before spending. The selected cohort requires a report+hash for each benchmark in that frozen cohort. Physical automation itself requires the repository branch to exist and to contain matching workflow/source. Checkout must have the approved baseline JSON; historic paired comparison JSON alone is not a baseline report.

For the generalization cohort select one design per job to stay within GitHub Actions job duration. Each job uploads full trial ledgers and per-design table projections. **Do not combine summary rows across jobs and claim a fully audited aggregate until source artifacts and trial identities have been reconciled.** A/D are not completed by simply generating schedules or tables.

## What to report in the paper

- **Table I:** design provenance/toolchain environment; unavailable baseline gate count/PPA remain unavailable.
- **Table II:** prospective three-arm Counter12 successes, verified Pareto deltas, calls, cost and physical work. Currently empty.
- **Table III / IIIb:** synthetic callback recovery (III) versus actual local EDA replay/safety blocks (IIIb); distinct data types.
- **Table IV:** 8 cases and 14 checks, explicit PASS/FAIL/NOT_RUN/UNAVAILABLE; EQY results only after an actual EQY job has succeeded.
- **Table V:** four-design three-arm outcome summary; currently 0/36 completed independent trials.
- **Case-study table / SVG:** three real historical post-route paired results (MAC improvement; two ALU64 area/power vs timing tradeoffs), *not* independent randomized agent trials.
- **Figures:** vector architecture and experiment matrix, and evidence-audited success/budget, recovery, and PPA trajectory figures. The success/budget and PPA trajectory figures must say unavailable until A/D trials produce real PPA data.

No activity-based energy improvements are claimed: OpenROAD default-activity power estimates are **not** measured energy.
