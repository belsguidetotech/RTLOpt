# RTLRecipe optimization and evidence v2

This revision preserves the existing `agents.run_campaign` entry point,
Academy agents, correctness reference, physical worker and results-only logs.
Use fresh campaign IDs and outputs for changed source/configuration. Do not
resume or rewrite a historical v1 campaign with this runtime.

## Settings

Non-secret defaults live in `agents/config.yaml`: Qwen3-Coder through the
OpenAI-compatible OpenRouter endpoint, pinned SiliconFlow FP8 route. Both
Designer and Learner can be independently overridden with the existing
`RTLOPT_*` variables. `RTLOPT_LLM_API_KEY` is still required. The Learner may
reuse that credential name only at the same endpoint when its own key is unset.
No key is stored in the configuration or experiment JSON. Explicit endpoint,
model, provider and sampling overrides should be set together when changing
inference services. `RTLOPT_LEARNER_RTL_CONTEXT_CHARS` and
`RTLOPT_LEARNER_FAILURE_LOG_CHARS` control the Learner's evidence budgets.

`--optimization-parent pareto` (default) lets the Designer refine a formally
verified, nondominated, worker-measured candidate with a useful metric gain.
`--optimization-parent golden` provides a golden-regeneration comparison arm.
The golden design remains the sole verification reference, and is never replaced.
When multiple nondominated implementations exist, use the most recently measured
unique vector as parent; equal vectors are recorded, not claimed to be equivalent
netlists. `--experience-chars` bounds the additional structured context. If the
required full parent and latest candidate do not fit, fail with an explicit error
instead of silently truncating them. Older history is bounded with omission counts.
Character limits are not provider token limits.

`--experience-from /path/to/old/result.json` opts into a completed, same-design
prior campaign with matching frozen inputs, correctness policy, and physical
contract. Historical recommendations and measured records are advisory only;
prior candidates never participate in the current campaign's PPA selection.
Omit this option for independent experimental arms. This is in-context memory,
not model training or automatic cross-design experience reuse.

## Verdicts and evidence

The result v2 `status` describes the worker-measured outcome under the fixed
strict routed Pareto objective. `campaign_status` separately indicates whether
all reserved attempts and required reflections finished. A useful tradeoff is
not a strict improvement. A run without measurements is `NOT_MEASURED`, not an
assertion of failed optimization. `measured_improvement_candidate_ids` and
`exploration_candidate_ids` are independent of `selected_candidate_ids`, which
continues to represent independent promotion (empty in this results-only flow).
All power estimates use default activity and are not workload energy claims.

The ledger and proposal bind the additional optimization context by SHA-256.
Every candidate still has to pass the unchanged independent correctness gates.

## Oracle dependencies

`[files].testbench_dependencies` is a TOML path-to-SHA256 table. Static quoted
includes, relative to the manifest directory, are expanded from pinned bytes
into an isolated simulation output file. Original testbench and dependency
sources remain unchanged. Undeclared, cyclic and tampered includes fail closed.
The SECDED manifest declares the original decoder and requires new qualification
because the manifest changed. Historical qualification receipts are not edited.
This is intentionally not a general multi-file SystemVerilog/package elaborator.

## Outstanding physical generalization

The seven complex L2/L3 designs still require a frozen dependency-aware RTL
filelist/parameter/include contract, local and worker elaboration parity,
whole-design equivalence and ORFS staging. CDC and reset-manager clock domains
require clock-specific timing, asynchronous relationships and physical metric
contracts. Do not bypass the existing standalone or single-clock restrictions
until these are implemented and validated. The four draft ORFS configurations
also require actual routed validation. No physical measurements are claimed by
this source migration.
