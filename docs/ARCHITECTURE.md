# RTLRecipe runtime

```text
agents/run_campaign.py          single campaign entry point and recovery
  rtlbaseline/                 baseline and shared EDA stages
  agents/coordinator.py        attempt admission, ordering and ledger
    designer.py                LLM hypothesis and candidate generation
    evaluator.py               deterministic correctness and synthesis
    learner.py                 evidence binding via LearningEngine
  agents/physical_automation.py  verified-candidate publication and collection
    scripts/physical/          worker verification, ORFS and result emission
    rtlbaseline/backends/      matched physical flow and metric parsing
    physical_selection.py      worker-result classification
  agents/reflective_learner.py  mandatory LLM interpretation and next strategy
```

The campaign runner passes validated physical results or rejection evidence to
LLM reflection. Reflection output is bound to the next Designer input by its
SHA-256 hash. Deterministic evidence processing is not a fallback LLM Learner.

## Evidence contracts

`agents/schemas.py` defines frozen experiment settings, the ledger envelope,
and result/evaluation records. Source fingerprints, artifact paths and SHA-256
hashes bind each campaign to its recorded inputs and runtime. The same paths
and bytes are required for recovery. A changed revision starts a new trial.

The independent evaluator separates compilation, simulation, formal proof,
and synthesis. Formal equivalence requires matching elaborated interfaces;
other parameterizations and protocol assumptions need their own reviewed
contracts. Only candidates passing all correctness and synthesis gates proceed
to hosted PPA. The worker repeats verification and uses matching pinned ORFS
settings and endpoints for baseline and candidate.

Only structured validated results are transmitted in Actions logs. Final
reports are generated locally. Worker-validated measurements are not an
independent physical replay or a candidate promotion authorization.

## Historical records

The [historical manifest](HISTORICAL_MANIFEST.json) indexes earlier immutable
revisions, input hashes and evidence. The retired local PPA sidecar and
independent replay path remain recoverable from Git history; do not run them
as the current experiment workflow. Existing evidence must not be rewritten.
