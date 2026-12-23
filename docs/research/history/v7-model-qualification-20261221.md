# RTLRecipe research findings — Version 7 (F17 pilot closeout)

Evidence checkpoint: **2026-12-21**, after Sonnet 4.6 F17 independent replay, both reflection bindings, and Kimi's bounded 8K recovery. [V6](v6.md) is the preceding frozen checkpoint; earlier snapshots remain unchanged. This update closes the eight-model exploratory qualification investigation under the tested configurations. It does not authorize a new runtime change or start the full ablation.

## R42 follow-up — Sonnet 4.6 F17 local metric reproduction completed

**Status: MEASURED / LOCAL REPLAY PASS.** The supplied independent local paired comparison for candidate `e8f4906a88e5`, publication commit `b629981fd7bf4e5c6328637ef67a5635142e2654`, reports PASS. Compare with the original hosted run [50913435527](https://github.com/belsguidetotech/RTLOpt/actions/runs/50913435527). Candidate SHA-256 `15e20fffaaa5ee4839422e1374ef74e33be4be16a2a4e281f295d3504a6ef14c` and settings SHA-256 `99c9a49932ca3dce8f845d6d0b42daafaf87bdddcd9bb6dde25fbb53b7e51f91` matched exactly.

| Post-route metric | Baseline | Hosted candidate | Local candidate | Change |
|---|---:|---:|---:|---|
| Default-activity estimated power (mW) | 0.00904502 | 0.0087967 | 0.0087967 | −2.745378% |
| Final standard-cell area (um²) | 516.746 | 516.746 | 516.746 | 0% |
| Setup WNS (ns) | 31.5 | 31.5284 | 31.5284 | +0.0284 ns |

Four generated candidate instances now have reported independent physical **metric-level** reproductions: F16 Sonnet 4.6, F17 Sonnet 4.6, F17 Sonnet 5.5 and F17 Qwen. Sonnet 4.6's two generations rediscovered the same majority-carry transformation; do not count them as distinct optimized architectures or as statistically independent evidence. All three F17 winning instances have now been replayed at reported metric level. A full raw-artifact digest audit is still separate; Sonnet 5.5's final-metric digest mismatch remains open. Evidence is from the user's supplied local terminal comparison, not a remote examination of the local machine. Estimated power is not actual silicon power or energy.

## R43 follow-up — Both Sonnet 4.6 feedback transitions verified

**Status: OBSERVED / FEEDBACK BINDINGS VERIFIED.** The first corrective reflection following measured tradeoff `a80e23db898c` has feedback SHA-256 `702e8774e6b7925110d722e65e55da229c1a200f9cb66eebc59393ba7cf129a6`. The user's comparison with the next Designer proposal, `3fd89848c988`, printed an exact match and `FIRST_FEEDBACK_BINDING: PASS`. The duplicate-module rejection was then reflected upon; its feedback SHA-256 `7246a6727953429d2fb5da791f6ebefcc9d1ca320da0ae01df5592cb59edb359` matches the final Designer proposal `e8f4906a88e5` as previously recorded in V6.

The sequence is now evidenced from measured regression → reflective transformation recommendation → rejected implementation with a module naming conflict → corrective reflection → verified majority-carry ripple candidate → independently reproduced PPA. It demonstrates delivery and adoption of specific feedback and successful recovery, not a controlled estimate of the Learner's causal effect. The rejected attempt never produced admissible PPA. The final carry-select suggestion remains untested.

## R46 — A larger completion cap enabled one measurement but did not qualify Kimi

**Status: OBSERVED / NOT QUALIFIED UNDER TESTED CONFIGURATIONS.** Kimi K3.1 Pro (`moonshotai/kimi-k3.1-pro`, pinned `moonshotai/mxfp4`) passed the original synthetic preflight, and both scored pilot instances passed physical identity. The 8K recovery used the same route, F17 runtime, unseeded omitted temperature and seed keys, three reserved slots per arm; hypothesis, RTL and Learner caps were each increased from 4,096 to 8,192, timeout to 360 seconds. Successful preflight at the original settings is not a new preflight receipt for the changed budget. No model or endpoint switch.

| Configuration | A status | B / C | Attempts started | Verified / measured | Eligible gain | Recorded cost USD |
|---|---|---|---:|---:|---|---:|
| 4K | INCOMPLETE / NOT_MEASURED | NOT_RUN / NOT_RUN | 1 | 0 / 0 | Not established | 0.046356 |
| 8K | INCOMPLETE / TRADEOFF | NOT_RUN / NOT_RUN | 2 | 1 / 1 | None observed; overall efficacy not established | 0.163216 |

The 4K failure `e2a4a8020896` was hypothesis EMPTY_TEXT, finish reason length, 4,096 completion tokens including 4,093 reasoning. The 8K study `f17-kimi-b8k-20261221T222741Z` reached formal proof and one worker PPA result, then a subsequent hypothesis `a43731d654fa` failed EMPTY_TEXT with finish reason length: 8,192 completion tokens including 8,189 reasoning, 2,698 prompt, 10,890 total. Thus exhaustion is directly established from both receipts, not inferred merely from INFERENCE_FAILED. No usable response text was produced on either failed call. No reflective Learner was invoked in either interrupted A campaign, so the model's Learner efficacy was not evaluated. The 8K report records three Designer calls, 23,264 total tokens and 481.042403 seconds inference latency (recorded calls only). Combined recorded inference cost across the two scored pilot instances is $0.209572, excluding preflights and initialization/EDA overhead.

The 8K identity [50914498283](https://github.com/belsguidetotech/RTLOpt/actions/runs/50914498283) and measured candidate [50915962182](https://github.com/belsguidetotech/RTLOpt/actions/runs/50915962182) succeeded. Candidate `8ad228f4bed3`, publication commit `a541e8886b9207acfd666cbec1e2114e7c634b17`, RTL SHA-256 `3d1d30ee2460f7e1f2ee9ce151f41890584bd936f0d2ddbba6109dffbda2da0c` implements a four-bit low ripple and two four-bit upper ripple instances with carry-select multiplexers. All worker correctness and implementation gates passed, with zero reported physical violations and the same settings identity in V6.

| Metric | Baseline | Candidate | Change |
|---|---:|---:|---|
| Default-activity estimated power (mW) | 0.00904502 | 0.00991455 | +9.613356% |
| Routed area (um²) | 516.746 | 646.870 | +25.181424% |
| Setup WNS (ns) | 31.5 | 32.8909 | +1.3909 ns (+4.415556%) |

This is a measured tradeoff in an incomplete campaign, similar in direction to several other carry-select results, not an eligible improvement or a full Kimi A/B/C comparison. Qualification false; do not sum the partial arm into a completed campaign denominator. No new independent replay is claimed for the tradeoff. Stop further Kimi budget recovery for this exploratory study; preserve original and recovery receipts, and classify as not qualified under these specific tested settings. No claim that Kimi is unable to optimize RTL generally, or that higher caps could never succeed.

## R45 follow-up — Ready for a prospective selection decision, not yet a full-study result

Six completed F17 configurations remain as recorded in R40 (18 complete campaigns, 54 reserved slots, 26 measured candidate attempts, 3 eligible C improvements; one configuration uses a different recovery budget). Kimi 8K adds **one** observed measurement outside that complete-configuration subtotal. Gemini and Kimi are not qualified under the tested budgets; retain all incomplete/not-run arms from all study instances for any overall scheduling summary. An overall cross-model score is not scientifically warranted from these exploratory, non-held-out single-design pilots.

| Status | Configurations |
|---|---|
| Qualified with eligible C improvement, exact reported local metric replay | Sonnet 5.5, Sonnet 4.6, Qwen Coder Next |
| Qualified without eligible improvement in this pilot | Astra, Fable hypothesis recovery, DeepSeek Flash |
| Not qualified under tested settings | Gemini Neon, Kimi K3.1 Pro |

Recommendation for the prospective 54-campaign mechanism study remains one fixed homogeneous Sonnet 5.5 pairing (greatest eligible power reduction in this exploratory adder; both role routes qualified, result replayed, feedback evidence). Sonnet 4.6 is a strong replicated-transformation alternative; Qwen is a lower recorded-cost alternative. This is a recommendation, not a selection based on held-out data or a demonstration that any model is best overall. User approval and exact successful-qualification configuration match are required before executing the full scheduled study. Freeze route, budget, evaluator, workflow and study identities; never choose a different model after observing a design outcome. Fable's recovery, Gemini and Kimi failures and historical F16 controls remain separate. No claim for heterogeneously paired models until separately qualified.

### Evidence closeout

Keep both Kimi pilot directories, original preflight, recovery configuration and log, failure receipts, identity and measured worker receipts; checksum archives and retain original paths and raw files where available. Keep Sonnet 4.6 F17 study and separate raw replay plus both feedback-binding records. Do not upload raw RTL logs, prompts, private paths, or unreviewed raw physical artifacts to this log. The broader study remains 54 campaigns (162 reserved slots) and the eventual benchmark uses the separate admitted 33-design cohort. No execution or protocol change introduced by V7.
