# RTLRecipe research findings — Version 6 (F16/F17 model qualification and replay)

Evidence checkpoint: **2026-12-21**, after the F17 Sonnet 4.6 pilot and reflection review, while its independent replay and the Kimi 8K recovery remain pending. Previous snapshots [V1](v1.md), [V2](v2.md), [V3](v3.md), [V4](v4.md) and [V5](v5.md) remain unchanged. This is a working research ledger, not a final benchmark or paper results table.

## Checkpoint summary

- F16 introduces one audited Learner response-format correction; F17 adds explicit hosted temperature omission and records whether the parameter was actually sent.
- Eight concrete hosted model/route configurations passed small synthetic role preflights; this is not equivalent to end-to-end qualification. Six F17 configurations subsequently completed all three arms (one used a distinct budget-recovery protocol).
- Three of those six completed configurations found an eligible improvement in Arm C; none in A or B. These are exploratory observations on **one already evaluated design**, not a cross-model leaderboard, a held-out result, or a causal estimate of reflection.
- F16 Sonnet 4.6, F17 Sonnet 5.5 and F17 Qwen winners have reported independent local physical metric reproduction. F17 Sonnet 4.6 separately rediscovered the F16 Boolean transformation; replay of its newly generated candidate remains pending at this cutoff.
- Qualified tradeoffs, inference failures, abandoned initialization, budget changes, and not-run arms remain part of the evidence. No candidate was automatically promoted. No 54-campaign or 33-design final study is claimed complete.

## R37 — Reflection-format recovery is distinct from RTL optimization recovery (F16)

**Status: IMPLEMENTED / LIVE QUALIFICATION OBSERVED.** Earlier mandatory reflective Learner failures interrupted Arm C even when a completion had been received. The documented Sonnet 4.6 example finished with `stop`, 1,073 completion tokens of 4,096, but failed JSON validation. The exact original Qwen failure code must come from its receipt; do not infer the same parser error.

[F16 commit](https://github.com/belsguidetotech/RTLOpt/commit/650acadd89bfebc814db04ccde66cf85edb3b2f2), `650acadd89bfebc814db04ccde66cf85edb3b2f2`, permits at most one format-only corrective request for an otherwise completed response with invalid JSON/object/fields/types/length. It preserves evidence, model/route and cap; it does not retry provider errors, timeouts, truncation or verification failures. The receipt and audit include both inference calls when correction is used. Generation, gate and attempt budgets remain fixed.

Two subsequent F16 homogeneous pilots completed all three arms (nine attempt slots each), with identity runs [50862871019](https://github.com/belsguidetotech/RTLOpt/actions/runs/50862871019) (Qwen Coder Next, 4 measured, all arm verdicts TRADEOFF, $0.0282752 recorded inference) and [50863158009](https://github.com/belsguidetotech/RTLOpt/actions/runs/50863158009) (Sonnet 4.6, 6 measured, A/B TRADEOFF and C IMPROVEMENT, $0.657978). These are separate historical controls; completion demonstrates live viability of the amended runtime, not the isolated effect of the correction. Audit actual correction usage from the retained `inference_attempts` receipts rather than assuming every reflection needed recovery.

The F16 winning Sonnet candidate `5b9f36110931` was measured in [50869173757](https://github.com/belsguidetotech/RTLOpt/actions/runs/50869173757), replayed by a separate hosted worker [50872400614](https://github.com/belsguidetotech/RTLOpt/actions/runs/50872400614), and then reproduced locally from raw paired physical outputs (see R42). Hosted repeat and independent local physical replay are different evidence levels.

## R38 — Hosted parameter compatibility requires explicit, audited omission (F17)

**Status: IMPLEMENTED / LIVE QUALIFICATION OBSERVED.** Some hosted routes do not accept the legacy temperature parameter. [F17 commit](https://github.com/belsguidetotech/RTLOpt/commit/00627da271e84b8f1efb0dd909d459837e3f58bf), `00627da271e84b8f1efb0dd909d459837e3f58bf`, adds independent Designer/Learner send-temperature flags and verifies actual transmitted policy in receipts. See [F17 source documentation at that revision](https://github.com/belsguidetotech/RTLOpt/blob/00627da271e84b8f1efb0dd909d459837e3f58bf/docs/F17_TEMPERATURE_OMISSION.md).

For these hosted F17 pilots, both temperature and seed keys were omitted; omission is not sending zero or null. Labels 11, 23 and 37 are local repetition labels in the unseeded protocol, not matched provider RNG streams, reproducibility guarantees or proven independent samples. The stored numeric temperature setting is not proof of transmission. Do not silently fall back to another route. F16 receipts remain bound to their original runtime and policy.

The original seven routes passed three small role checks each (F12 structured hypothesis, standalone adder generation, structured Learner reflection); Kimi passed a subsequent analogous preflight. End-to-end prompts are larger and can exhaust the completion budget despite preflight success (R39). Both agent roles use the same concrete model and route within these homogeneous pilots when called; A/B do not use the reflective LLM Learner by the ablation definition.

## R39 — Reasoning-token exhaustion, not failed circuit optimization

**Status: OBSERVED / BUDGET RECOVERY SEPARATELY LABELED.** Route-level PASS did not guarantee sufficient visible output. Reserve separate statuses for inference abort, contract rejection, failed verification, measured no-gain/tradeoff and eligible improvement.

| Model/configuration | Observed evidence | Disposition |
|---|---|---|
| Claude Fable 5.2, initial 4K | A incomplete: hypothesis truncated at 4,096 completion tokens including 2,178 reasoning; B/C NOT_RUN; $0.503112 recorded | Preserve negative receipt; new explicit recovery |
| Fable, 4K→8K hypothesis recovery | All three arms complete; no eligible improvement (R40) | Qualified, not selected for further optimization at this checkpoint |
| Gemini 4 Neon, initial 4K | Hypothesis EMPTY_TEXT, length; all 4,096 completion tokens reasoning; identity [50896905142](https://github.com/belsguidetotech/RTLOpt/actions/runs/50896905142) | A incomplete; B/C NOT_RUN; $0.070416 recorded |
| Gemini, 8K hypothesis recovery | Hypothesis 4K empty, 8K succeeded (7,161 completion, 6,027 reasoning); subsequent RTL 4K entirely reasoning, EMPTY_TEXT; identity [50904060662](https://github.com/belsguidetotech/RTLOpt/actions/runs/50904060662) | A incomplete; B/C NOT_RUN; $0.259887 recorded |
| Gemini, v3 4K→8K Designer stage recovery | Both 4,096 and 8,192 hypothesis completions entirely reasoning, EMPTY_TEXT; identity [50905742716](https://github.com/belsguidetotech/RTLOpt/actions/runs/50905742716) | Not qualified under tested budgets; $0.19960725 recorded |
| Kimi K3.1 Pro, 4K | 4,096 completion tokens, 4,093 reasoning, length/EMPTY_TEXT; 2,698 prompt; one recorded call, 140.247 s, $0.046356; identity [50912247632](https://github.com/belsguidetotech/RTLOpt/actions/runs/50912247632) | A incomplete; B/C NOT_RUN; no candidate PPA; bounded 8K recovery pending |

The Kimi initialization earlier hit a 404 when polling [50909618388](https://github.com/belsguidetotech/RTLOpt/actions/runs/50909618388). The worker later succeeded and the identity report was recovered using its existing run ID; transient visibility delay is plausible, not proved. No candidate attempt had started. The runner does not expose study-initialization resume via CLI; a fresh named pilot dispatched 50912247632. A separate Qwen duplicate launch produced an identity control [50907399549](https://github.com/belsguidetotech/RTLOpt/actions/runs/50907399549); do not count it as another completed replication. Review cancellation/partial receipts separately.

Kimi recovery raises the hypothesis, RTL and Learner caps to 8,192 and extends request timeouts to 360 s while keeping the route and F17 runtime fixed. This is a new budget configuration, not an identical repetition. Do not grant unlimited retries; if still incomplete, retain both outcomes and mark qualification not established under tested settings. No optimization efficacy conclusion follows from Gemini/Kimi's missing PPA.

## R40 — F17 exploratory end-to-end model qualification outcomes

**Status: MEASURED / EXPLORATORY.** All rows concern the single frozen `rtllm_v21_adder_8bit` combinational design at local label 11 and three reserved attempts per arm. The preflight and identity worker do not count as scored attempts. The default hypothesis, RTL and Learner caps are 4,096; Fable recovery is explicitly different. Report recorded inference cost only (provider receipts; unrecorded retries may be absent), excluding separate preflights, earlier unsuccessful configurations and EDA costs.

| Concrete model | Pinned route | Identity worker | A / B / C verdicts | Measured A/B/C | Eligible improvements | Recorded cost USD |
|---|---|---|---|---|---:|---:|
| openai/gpt-6.3-astra | openai | [50884929291](https://github.com/belsguidetotech/RTLOpt/actions/runs/50884929291) | TRADEOFF / TRADEOFF / TRADEOFF | 1/2/1 | 0 | 2.1357164 |
| anthropic/claude-fable-5.2 (hypothesis recovery) | anthropic | [50895262965](https://github.com/belsguidetotech/RTLOpt/actions/runs/50895262965) | TRADEOFF / TRADEOFF / TRADEOFF | 1/2/2 | 0 | 6.185640 |
| anthropic/claude-sonnet-5.5 | anthropic | [50893325460](https://github.com/belsguidetotech/RTLOpt/actions/runs/50893325460) | NOT_MEASURED / TRADEOFF / IMPROVEMENT | 0/1/2 | 1 | 0.671724 |
| deepseek/deepseek-v4.1-flash-1214 | siliconflow/fp8 | [50900953386](https://github.com/belsguidetotech/RTLOpt/actions/runs/50900953386) | TRADEOFF / TRADEOFF / TRADEOFF | 1/2/2 | 0 | 0.030022239 |
| qwen/qwen3-coder-next | parasail/bf16 | [50904414597](https://github.com/belsguidetotech/RTLOpt/actions/runs/50904414597) | TRADEOFF / TRADEOFF / IMPROVEMENT | 1/2/1 | 1 | 0.0382696 |
| anthropic/claude-sonnet-4.6 | anthropic | [50908228025](https://github.com/belsguidetotech/RTLOpt/actions/runs/50908228025) | TRADEOFF / TRADEOFF / IMPROVEMENT | 1/2/2 | 1 | 0.656574 |
| google/gemini-4-neon | google-ai-studio | R39 | INCOMPLETE / NOT_RUN / NOT_RUN (each tested configuration) | 0/0/0 | Not established | R39 |
| moonshotai/kimi-k3.1-pro | moonshotai/mxfp4 | R39 | INCOMPLETE / NOT_RUN / NOT_RUN (4K) | 0/0/0 | Not established | R39 |

The first six rows qualify under the study audit: 18 complete campaigns, 54 attempt slots, 26 measured candidate attempts and three eligible improvements, explicitly restricted to those six completed configurations. This conditional subtotal is **not** an overall schedule denominator; failed/unfinished pilot study instances and budget recoveries are separately recorded as in R39. No gain on this adder does not establish ineffectiveness on other designs. A Sonnet 5.5 A campaign can be COMPLETE but NOT_MEASURED because all slots were consumed without physical admission.

Three improvements occur in C only. A has a frozen initial contract, B gets deterministic evaluation evidence, C also gets an LLM reflection; all use the same deterministic verification and physical gates. This pattern motivates, but does not replace, the paired full ablation. Different provider routes/quantizations, prompt histories, stochastic output and the Fable recovery policy confound cross-row comparisons. The nominal 4K output cap is not an equal token/call/cost budget, especially when C adds inference. The recorded Qwen pilot cost was about 17.6 times lower than Sonnet 5.5 in these specific reports, not a general efficiency ratio.

## R41 — Verified routed PPA, repeated transformation discovery and identity controls

**Status: MEASURED; replay status in R42.** Frozen baseline: estimated default-activity power 0.00904502 mW, final standard-cell area 516.746 um², setup WNS +31.5 ns. Same SKY130HD combinational physical profile, ORFS revision `64939f3717ad7c694199ba04cb98924b98022868`, container `openroad/orfs@sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347`, settings SHA-256 `99c9a49932ca3dce8f845d6d0b42daafaf87bdddcd9bb6dde25fbb53b7e51f91` and golden RTL SHA-256 `ec6f653763cb7ccd07afa7223f4b66d5f9c37f307eb4cb1606fdfa556a7f444f`. Design manifest SHA-256 `a2b456b8e98d164f31d3c6c30fce0dc19819444414cfc895d60905a981ba0300`; physical pins SHA-256 `99bf7ad1891c6ca366225caadc489cd7fc054d221e0fbcb10e1da11823743dce`.

| Candidate | Hosted run | Estimated power mW (change) | Routed area um² | Setup WNS ns (absolute gain) | Mapped synthesis area um² / count |
|---|---|---|---:|---|---|
| F16 Sonnet 4.6 `5b9f36110931` | [50869173757](https://github.com/belsguidetotech/RTLOpt/actions/runs/50869173757) | 0.0087967 (−2.745378%) | 516.746 | 31.5284 (+0.0284) | 220.211 / 16 |
| F17 Sonnet 5.5 `77aa7644edd0` | [50895371675](https://github.com/belsguidetotech/RTLOpt/actions/runs/50895371675) | 0.0085931 (−4.996341%) | 516.746 | 31.5229 (+0.0229) | 160.154 / 8 |
| F17 Qwen `b5f314065630` | [50908682962](https://github.com/belsguidetotech/RTLOpt/actions/runs/50908682962) | 0.00898942 (−0.614703%) | 516.746 | 31.5429 (+0.0429) | 220.211 / 16 |
| F17 Sonnet 4.6 `e8f4906a88e5` | [50913435527](https://github.com/belsguidetotech/RTLOpt/actions/runs/50913435527) | 0.0087967 (−2.745378%) | 516.746 | 31.5284 (+0.0284) | 220.211 / 16 |

All four winning hosted reports pass compilation, original functional simulation, formal equivalence, generic synthesis and final implementation equivalence, with zero setup, hold, detailed-route DRC and antenna violations. No promotion or silicon result is implied. Default-activity estimated power is not measured energy, and the large positive setup slack is not clock frequency or throughput. For this combinational scenario, report absolute WNS in ns; do not derive fmax from WNS.

Candidate identity and provenance (source bytes distinguish independent generations from EDA replay):

| Candidate | Published worker commit | Candidate RTL SHA-256 |
|---|---|---|
| F16 Sonnet 4.6 | `ff2df4d49553a8d78656621fc226ef0f76506d4e` | `05c106c07941eca995a1b6d535ac82a6d3f535f3b1b8fbc524a06e6e74237680` |
| F17 Sonnet 5.5 | `91f7e235698939e6f2bdae6334d0472e1d87798b` | `f5e0646cee6abeb2fcba3b1b5e353d785636390edbb55d92cca857756fbecd30` |
| F17 Qwen | `272ebb838584d9efbd7910dd65d1371e3ba84b1c` | `13f769f343310299701102de9ad6845f068a3637dcc14ac3ad138e6078ac4dbf` |
| F17 Sonnet 4.6 | `b629981fd7bf4e5c6328637ef67a5635142e2654` | `15e20fffaaa5ee4839422e1374ef74e33be4be16a2a4e281f295d3504a6ef14c` |

F16 and F17 Sonnet 4.6 separately emitted equivalent majority-carry equations and retained eight full-adder instances. Source bytes differ (formatting and operand order), but the hosted synthesis, routing and final-metrics digests match across these two candidates, as do all reported PPA values. This is repeated discovery in separate campaigns, not evidence of statistical independence or a new distinct physical optimization. In the F17 Sonnet 4.6 study, candidates `8dcdbf5a47ed`, `9f641128350f` and `a80e23db898c` have identical RTL SHA-256 and measured tradeoffs (+27.47% power, +34.62% area, +1.9533 ns WNS); retain all scheduled attempts but distinguish byte-identical candidates in diversity analysis.

## R42 — Independent raw-evidence replay and reproducibility scope

**Status: MEASURED / LOCAL METRIC REPRODUCTION OBSERVED.** Use a fresh detached worktree of the exact publication commit, a fresh checkout of pinned ORFS source and matched baseline/candidate implementations. Run original verification, post-route comparison and physical checks. Local replay is a separate process with fresh outputs, not an inference rerun or hosted result copied to a new path. The local Apple Silicon host needed x86_64 Docker emulation with Rosetta disabled (the original binary startup returned illegal instruction with Rosetta) and `KMP_AFFINITY=disabled` (the QEMU route previously aborted); these were environment compatibility changes, not an SDC or candidate change. Preserve provenance and compare exact settings and metric values.

| Winner | Local evidence reported at checkpoint |
|---|---|
| F16 Sonnet 4.6 | PASS, candidate/settings hashes and all three metrics reproduced; retain raw replay plus historical hosted repeat |
| F17 Sonnet 5.5 | PASS; six identity fields and all principal metrics exactly matched; synthesis and routing digests matched, final-metrics file digests differed for both baseline and candidate. Cause not established. |
| F17 Qwen | PASS; candidate/settings hashes and all principal metrics exactly matched. Full raw-artifact digest comparison still to audit. |
| F17 Sonnet 4.6 | Hosted PASS with same transformation/digests as F16; separate local replay of F17 published candidate pending at cutoff. |

Keep local raw implementation outputs, verification reports, manifests, comparison reports, hosted receipts, audit JSON, logs, study manifests and checksums in the external evidence archive; a compact report tar alone is not a complete raw-layout archive. The log records supplied local terminal evidence and directly checked hosted worker results, not independent access to the user's machine. No claim of bitwise identity of all artifacts, robustness across implementation seeds/corners, or actual silicon power.

## R43 — Evidence-bound reflection and recovery: two distinct correctness failures

**Status: OBSERVED; mechanism supported, causal effect unproved.**

Sonnet 5.5 Arm C: first candidate `69663c642211` passed simulation but EQY was INCONCLUSIVE; its carry array assigned c[0] to carry-in, while the reference uses c[0] for carry-out of bit 0. Same-name internal cutpoints can match different semantic signals. The Learner correctly suggested aligned internal carry meanings, shared propagate/generate and a flattened ripple implementation. The next candidate `77aa7644edd0` implemented that transformation, proved equivalent and was measured. Accepted reflection feedback SHA-256 `50101e77e79431e8a86be52d9a7b79be03feeef70d7de783a0f9bb70c1fc34c9` exactly matched the winning Designer's feedback field. A later mux-carry candidate `8d9c7d590daf` traded +34.9% estimated power and +44.8% routed area for better WNS. Its reflection recommended reverting; no extra attempt was added. An inconclusive internal partition is not proof of a functional I/O mismatch. The Boolean explanation does not establish unrestricted four-state X/Z semantics beyond the frozen verification contract.

Sonnet 4.6 F17 Arm C: `a80e23db898c` was proved but direct behavioral addition produced the tradeoff above. The reflective Learner recommended restoring the eight full-adder hierarchy with explicit XOR sum and majority carry. Attempt `3fd89848c988` introduced a duplicate module name that conflicted with the oracle, a compilation/integration failure, not a measured functional mismatch. Its accepted reflection preserved the transformation while fixing the module contract. Its feedback hash `7246a6727953429d2fb5da791f6ebefcc9d1ca320da0ae01df5592cb59edb359` exactly matches the winning `e8f4906a88e5` proposal's learning-feedback field, and the actual candidate implements the proposed equations. First-to-second feedback binding remains to be confirmed from the saved proposal if not already audited. The final reflection proposed carry-select after the winning slot; untested. The reflection hypothesizes fine-grained mapping benefits, not a verified cell-level causal explanation.

```mermaid
flowchart TD
  A[Verified monolithic adder] --> B[Worker: power and area regression]
  B --> C[Learner: retain hierarchy and majority carry]
  C --> D[Candidate rejected: duplicate module]
  D --> E[Learner: correct module name and keep transformation]
  E --> F[Designer receives bound feedback]
  F --> G[Formal proof and physical improvement]
```

This supports the existence of a functioning, traceable evidence-feedback mechanism. Hash binding establishes delivery and candidate code demonstrates adoption; it does not prove necessity or causal benefit over deterministic feedback. Do not claim a full causal mediation chain merely from chronology.

## R44 — Reflection content quality and physical objectives matter independently of format and proof

**Status: OBSERVED / PROPOSED FOLLOW-UP.** Accepted reflection JSON is syntactically qualified advice, not a verified diagnosis. Qwen diagnosed carry-index correspondence but incorrectly treated a valid N+1 carry-in convention as an arithmetic bug and misstated some carry/sum equations. Its winning Designer nevertheless retained reference-aligned carry-out names and used explicit XOR/propagate carry. Its small routed gain was locally reproduced, with unchanged mapped synthesis area/count and synthesis digest. Do not claim the Learner's inaccurate explanation was proved; inspect its feedback binding and underlying formal partition evidence.

DeepSeek Arm C: initial prefix candidate `cf7c352c0020` was generation-rejected with truncation/syntax evidence (no PPA); the Learner appropriately distinguished lack of a valid program from lack of optimization efficacy. A subsequent two-block carry-select candidate `03c2f40638cf` proved but increased routed area 34.87% and power 33.07%, improving WNS 1.5957 ns ([50905354825](https://github.com/belsguidetotech/RTLOpt/actions/runs/50905354825)). Conditional-increment `7759227db538` remained a tradeoff, though penalties fell to +25.67% area, +19.16% power and +1.1464 ns WNS ([50906511900](https://github.com/belsguidetotech/RTLOpt/actions/runs/50906511900)). The final direct-addition proposal was not evaluated. This is useful negative evidence of strategy refinement under physical feedback, not an eligible improvement.

Astra and recovered Fable produced formal/physical PASS tradeoff candidates rather than eligible gains; retain their measured results. For Astra's explicit RTL search, carry-skip, redundant group arithmetic and mux carry are examples of transformations that can add logic; the measured tradeoffs, not hypothesized mapper choices, determine official outcomes. For an already loose timing constraint, added area/power may be unjustified even if positive WNS increases. Mapped synthesis area/count is distinct from generic Yosys counts, and neither substitutes for routed area. Sonnet 5.5 mapped count fell 16→8 and mapped area 220.211→160.154 um², yet routed area stayed 516.746 um². Do not infer energy, technology-specific cell packing or glitch-power improvements from these counts.

For future research (not a change to F17): evaluate factual reflection quality, evidence-grounded diagnosis, proposed-transformation adoption, recovery transitions, identical RTL repeats and mapped-netlist evidence separately. Prefer deterministic evaluator statuses for grades. Do not add new gates or alter reflection prompts mid-study based on these qualitative observations.

## R45 — Freeze a configuration for the controlled ablation; separate model selection from benchmark claims

**Status: PROPOSED / FULL STUDY NOT STARTED AT CUTOFF.** Lead candidate for a single fixed homogeneous configuration is Sonnet 5.5 (largest eligible measured power reduction in this specific exploratory adder pilot), with Sonnet 4.6 (repeated transformation discovery, similar recorded cost) and Qwen Coder Next (substantially lower recorded inference cost) as credible alternatives. This is a working recommendation, not a final selection or model ranking. Finish Kimi's bounded recovery and Sonnet 4.6 replay; preserve all earlier configurations. Do not repeat a qualified negative outcome merely to find a win.

The preregistered full study is **6 previously evaluated exploratory designs × 3 arms × 3 local repetition labels = 54 scheduled campaigns, 162 reserved candidate slots**. Arm A frozen initial contract; B deterministic evaluation feedback; C B plus LLM reflection. All use the same evaluator, physical admission, fixed attempt budget and eligibility criteria. Model/route, budget policy, toolchain, runtime and source identities must match a successful qualification snapshot, with fresh study IDs and isolated publication branches. A/B intentionally do not invoke reflective Learner; C uses it. Analyze B−A and C−B within matched design/repetition blocks. Keep failed/rejected/incomplete/unmeasured slots in the scheduled denominator; report complete-case PPA separately, and include admission/recovery, resource and latency measures. Label unseeded repetition correctly. Do not interpret these previously evaluated designs as held out or treat attempts within an adaptive campaign as independent samples.

After selecting a configuration, run the frozen 54-campaign comparison; aggregate and audit all evidence before the broader 33-admitted-design workflow benchmark. Use a single fixed model pairing/workflow within the final benchmark for interpretable comparisons; if desired, preregister heterogeneous Designer/Learner pairings as a separate experiment, not a model swap mid-campaign or post-hoc per-design selection. Keep all 49 design inventory dispositions and the established 8-family/14-check taxonomy distinct from the 33 admitted cohort and the six-design ablation subset. No 14-task scalar or full benchmark result is inferred from these pilots.

### Closeout checklist

- Preserve each pilot report, study/config/route receipt and failed configuration; verify checksums on original outside-repo archives.
- Confirm Sonnet 4.6 F17 independent replay and the first feedback transition; verify local physical digests where available and investigate Sonnet 5.5 final-metrics digest mismatch.
- Record Kimi recovery result (pending); stop bounded recovery if incompatible rather than increasing caps without a new protocol.
- Make a prospective single model/route/budget decision, independently qualify any new combination, and run the scheduled study only when its frozen qualification matches.
- Before paper submission, independently audit raw evidence into reproducible aggregate tables. Do not convert missing measurements to zero, formal inconclusive to a proof failure, or estimated power to energy.

No framework change, benchmark/oracle change, physical dispatch or raw artifact publication is introduced by this documentation checkpoint.
