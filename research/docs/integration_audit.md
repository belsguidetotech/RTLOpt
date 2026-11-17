# Outstanding branch integration audit

Audit date: 2026-11-17. Repository: `belsguidetotech/RTLOpt`.

## Verified starting point

- Working directory: `/Users/bellaho/Desktop/skillbuilder/0ml/computing/RTLOpt-codex`.
- Working branch: `research/integration-audit-20261117`; base: `main`.
- Initial Git status was clean. `git fetch origin --prune` succeeded.
- Initial `HEAD`, local `main`, and freshly fetched `origin/main` were identical:
  `bfc65accc765886437ab8162cd127c70b02d60f1`.
- [PR #15](https://github.com/belsguidetotech/RTLOpt/pull/15), “Stabilize agent learning and physical feedback workflow,” was merged into `main` at 2026-11-17 14:15:58 UTC. GitHub metadata and local Git ancestry agree. Its merge commit is the starting point above; it contains `6002864` (learning/physical feedback) and `f7b9c7a` (frontier compatibility fixtures).

The merged changes include reflective learning, validated local lesson replay,
feedback visibility modes, physical eligibility gates, novelty detection, model
seed handling, and frontier compatibility tests. They remain in place.

## Branch comparison and decisions

Counts below are `git rev-list --left-right --count origin/main...origin/<branch>`
after fetching: commits unique to main / commits unique to the historical branch.
These are ancestry counts, not counts of missing features. Both merge-base diffs
and current source were inspected; no historical branch was merged wholesale.

| Branch | Fetched tip | Main / branch commits | Decision |
| --- | --- | --- | --- |
| `feature/api-reproducibility-step1-20261114` | `11b148a16b9be11da4adb4066718f65ffe4849a7` | 31 / 7 | Retain the current inference stack; no runtime replacement. |
| `feature/configurable-inference-recovery` | `10c7f43d71ac39e5ed3f1a0eca854ee0ac432b37` | 11 / 10 | Port missing profiles, CLI wiring, failure outcomes and ledger recovery; retain newer orchestration behavior. |
| `physical/rtlopt-alu64-001` | `5848c67c17a32dab54f378b0422a27903c26bebc` | 13 / 2 | Preserve its two missing candidate files. The ALU64 profile and OpenROAD netlist fixes already reached main through PR #14. |
| `physical/rtlopt-fsm-qwen3-001` | `206e47bdb5f1ec479dcab12f597646e5cc467f41` | 17 / 4 | Preserve all four candidate files, including an exact duplicate, with provenance. |
| `test/counter12-physical` | `6c56e61cc539004d2a4ce5c1e602cae486976a47` | 23 / 2 | Preserve both missing Counter12 candidate files; retain the current physical workflows. |

### API reproducibility branch

The missing historical `agents/model_runtime.py` is a parallel adapter for native
OpenAI Responses, OpenAI-compatible chat, and local vLLM. Its full prompt/response
traces and tests target that adapter. Current `agents/inference/client.py`,
Designer evidence, and provenance already provide pinned-model chat, secure
endpoint validation, request/prompt/response hashes, token usage, latency, seed
controls, sanitized failure metadata and lazy local vLLM loading. The historical
`CandidateToolAdapter.run_generic_synthesis` return-value and post-execution
immutability fix is already implemented on main.

Do not introduce a second runtime, its `openai` production dependency, or its
changed default provider/model/configuration. Native Responses API support and
full-text trace replay remain unintegrated capabilities; they would need a
separate adapter design and dependency approval. Existing captured hashes are
audit evidence, not a promise of deterministic hosted-model replay. The old
runtime's API/model routing is less restrictive than the current adapter and
must not replace it.

### Configurable inference recovery branch

Main already had `InferencePolicy`, its loader, bounded Designer stage retry
logic, policy fingerprints in Designer evidence, and failure artifact writing.
The missing functionality was selecting a profile through the CLI, passing its
recovery decision to the Coordinator, and handling failure evidence as a bounded
campaign outcome instead of losing control of the loop through an exception.

Integrated selectively:

- Provider profile YAML files and offline policy/retry tests from the historical branch.
- Explicit profile selection with `RTLOPT_INFERENCE_POLICY`. Without it, existing token defaults, exception behavior and legacy campaign signatures remain unchanged.
- Stage overrides remain bounded by the selected profile's output ceiling. Existing `RTLOPT_LLM_SEED`, `RTLOPT_LLM_SEND_SEED`, PPA prompts and model settings remain available.
- With a profile, Designer failures return `INFERENCE_FAILED` after persisting evidence. They create no proposal eligible for evaluation; a failed repair may leave partial candidate bytes, which remain ineligible.
- Coordinator records failure metadata and the evidence hash in its append-only ledger. Each failure consumes one attempt. Profile and recovery settings enter the campaign signature; resume validates the evidence hash, identity and safe path.
- Recoverable outcomes cannot reach Evaluator, Learner, physical dispatch or promotion. Campaigns stop or continue according to the profile within the existing attempt limit. Blinded/seeded feedback modes, novelty guards and reflection remain intact.
- Campaign reporting handles absent proposals and exits unsuccessfully when every attempt failed during inference. The interactive Designer reports a structured failure without displaying it as a completed candidate.

Example opt-in (after verifying the selected model AND endpoint output limits):

```bash
RTLOPT_INFERENCE_POLICY=configs/inference/openai_compatible.yaml \
  uv run python -m agents.run_campaign <existing campaign arguments>
```

The profiles are examples, not inferred model capability guarantees. The local
vLLM profile caps output at 4096 tokens; prompt plus output must still fit the
configured context. No profile was activated for a paid/model campaign during
this audit. Historical replacements of `coordinator.py`, `designer.py` and the
runners were rejected because they omit newer PR #15 functionality.

### Physical candidate preservation

[The candidate inventory](integration_candidates.json) records each artifact's
original branch, fetched commit, full SHA-256, frozen manifest, duplicate relation
and `preserved_unpromoted` disposition. All eight RTL files were copied byte for
byte from their source commits; golden RTL, specifications, testbenches, physical
constraints, toolchain pins and baseline reports were untouched.

- ALU64: `efaa30878809` shares add/sub arithmetic; `f530cb87c22f` factors XOR/XNOR logic.
- FSM: `a31cdb86bcca`, `a7d929d0b9e3`, `ac24980e1eeb`, and `add99a6bc087` retain closely related state/output logic. `ac24980e1eeb` is byte-identical to `a7d929d0b9e3`; the other variants change literal spelling or parentheses. Preserve historical identities, but do not treat these as independent improvements.
- Counter12: `3e1b214e6917` uses explicit count/hold branches; `9d6237ee2769` expresses the transition as a conditional assignment. Their syntax alone establishes no PPA benefit.

“Publish verified” historical commit messages are not imported verification
certificates. These branches contain candidate RTL, not complete hash-bound
physical measurement bundles. No candidate is promoted, assigned a new PPA
improvement, or claimed formally verified by this audit.

## Validation

Used the existing active RTLOpt uv environment (`--active --no-sync`), without
installing dependencies or changing `pyproject.toml`/`uv.lock`. Python 3.14.2,
pytest 9.1.1, Ruff 0.17.2; local EDA: Icarus Verilog 13.0 and Yosys 0.70+post
(`0c11ea098be065e585a90a06e7b7da49936cf231`).

Commands:

```bash
uv run --active --no-sync ruff check .
uv run --active --no-sync ruff format --check .
uv run --active --no-sync python -m pytest -v
uv run --active --no-sync python -m pytest -q \
  tests/test_agent_loop.py tests/test_inference_policy.py \
  tests/test_inference_retry.py tests/test_inference_budget_and_failure.py \
  tests/test_feedback_ablation_modes.py tests/test_physical_loop_callback.py
uv run --active --no-sync python -m pytest -q tests/test_integration_candidates.py
git diff --check
```

Results: full pytest suite **370 passed, 15 subtests passed**; focused recovery and
feedback checks **64 passed, 2 subtests passed**; candidate checks **16 passed**.
Ruff lint and formatting passed. All eight historical candidates compiled,
passed the unchanged self-checking simulation, and synthesized with Yosys through
the existing `rtlbaseline` adapters. These are local correctness/synthesis checks,
not physical comparisons. Regression coverage includes budget escalation,
non-budget errors, failure-to-success recovery, no EDA/PPA on inference failure,
restart budget retention, policy changes, tampered evidence and path/symlink
rejection. Existing formal, learning, Coordinator and OpenROAD adapter tests pass.

EQY and OpenROAD executables are unavailable on this host. New real formal and
placed/routed PPA runs were **not run**; their existing adapters and workflows
were preserved. No new mapped/physical area, timing, power or energy results are
claimed. Before promoting any preserved candidate, rerun the required formal
and paired physical flow with matching pinned resources and immutable reference
evidence. Remote model inference, commercial EDA and optimization campaigns were
not launched.
