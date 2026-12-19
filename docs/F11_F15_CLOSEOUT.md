# F11–F15 correctness-aware campaign integration

This package changes the existing Academy runtime, not the independent evaluation gates.
Use a fresh campaign ID and output directory after applying it; existing campaign receipts
are revision-bound and must not be resumed under changed runtime code.

- F11: the CLI freezes the manifest, golden RTL, independent oracle, specification and optional
  constraints/workload in `ExperimentSettings.behavioral_contract`, which is replay-checked
  against the frozen inputs. The structural obligations are not assertions or formal proofs.
- F12: the Designer's existing hypothesis call returns a typed JSON object identifying concrete
  transformation, affected obligation IDs, unverified expected PPA effect, risk and verification
  plan. Invalid JSON/unknown IDs fail the existing inference path. The second model call still
  generates complete RTL; the evaluator independently checks all required gates.
- F13: actual local simulation/formal failure guides the next ordinary fixed-budget attempt
  toward repair or regeneration. An inconclusive proof is not a demonstrated mismatch.
  Failed RTL is diagnostic context only, never a physically eligible parent by virtue of repair.
- F14: EQY VCD diagnostics matching `strategies/**/trace*.vcd` are captured only after an
  unproved result; the first deterministic nonempty trace is hash-bound. The Learner and
  next Designer receive bounded excerpts and provenance. No trace is invented if not emitted.
  VCD existence does not prove inequivalence, and this package does not replay the trace.
- F15: existing verified Pareto-parent selection, bounded histories, and explicit same-design
  historical experience remain intact. Advisory experience does not become measured PPA.

## Regression and live validation

From the existing framework checkout, with the existing locked environment activated:

```sh
python -m pytest tests/test_correctness_guidance.py tests/test_behavioral_contract.py -q
python -m pytest -q
python -m ruff check agents/correctness_guidance.py agents/formal_diagnostics.py agents/run_campaign.py agents/schemas.py agents/designer.py agents/reflective_learner.py agents/evaluation_engine.py agents/optimization_experience.py rtlbaseline/stages/equivalence.py tests/test_correctness_guidance.py
```

Use the documented `agents.run_campaign run` CLI with authorized Designer/Learner endpoints,
a confirmed single-clock or combinational design and matching physical pins, fresh output,
fixed budget of at least two attempts, and explicit publication authorization. First use the
same design and seed as the previous pilot to compare, then repeat with another seed.

To qualify F13/F14 experimentally, require a real failed attempt and subsequent fresh candidate;
require frozen simulation/formal gates on any claimed repair. If EQY produces no VCD, report
that and use only the available hash-bound status/logs. For F15 compare an equal-budget
`--optimization-parent golden` control with `pareto`, followed by an explicit `--experience-from`
run using a completed same-design campaign. Do not count identity controls, no-gain candidates,
failed attempts, or worker-only results as independently promoted designs.

F09 remains a separate identity-only admission path. This patch does not enable autonomous
multi-clock optimization, modify ORFS pins or publish PPA artifacts.
