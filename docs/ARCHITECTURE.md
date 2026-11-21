# RTLRecipe runtime

```text
agents/run_campaign.py           prepare, run and resume isolated seeded trials
├── rtlbaseline/                manifest, baseline, shared EDA execution
├── agents/coordinator.py        attempt admission, ordering and ledger
│   ├── designer.py              bounded inference and isolated candidate RTL
│   ├── evaluator.py             deterministic evaluation via EvaluationEngine
│   └── learner.py               deterministic feedback via LearningEngine
└── agents/physical_automation.py   optional gated ORFS dispatch and replay
    ├── scripts/physical/          worker verification and ORFS inputs
    ├── rtlbaseline/backends/      paired ORFS settings and metric parsing
    └── agents/physical_evidence.py, physical_selection.py
```

| Module | Inputs | Outputs |
| --- | --- | --- |
| `rtlbaseline.config`, `runner`, `reports` | Manifest, golden RTL, independent oracle, optional SDC and Liberty | Baseline JSON, measured generic or mapped metrics and raw logs |
| `agents.context`, `candidate_handoff`, `candidate_validation` | Baseline and proposal, paths, hashes and frozen evaluation policy | Canonical references and validated candidate configuration |
| `agents.run_campaign`, `coordinator` | Model settings, design context, objective, oracle and attempt budget | Trial settings, audit ledger, deterministic selection and result |
| `agents.designer`, `inference` | Golden source, specification, baseline metrics and prior lesson | Hypothesis, standalone candidate RTL, preflight and inference trajectory |
| `agents.evaluation_engine`, `evaluation_tools`, `rtlbaseline.stages` | Frozen request and candidate | Independent compile, simulation, interface check, EQY, synthesis, optional mapping or physical replay |
| `agents.learning_engine` | Persisted proposal and typed evaluation | Structured lesson, Markdown summary and advice for the next attempt |
| `agents.physical_automation`, `rtlbaseline.backends.orfs_pair`, `agents.physical_evidence` | Proved candidate, reviewed ORFS pins, verified worker receipts | Matched routed measurements, session provenance, replayed evaluation and Pareto selection |

## Evidence contracts

`agents/schemas.py` defines `rtlrecipe.experiment.v1` (inputs, source hashes, tools, settings, budget), `rtlrecipe.event.v1` (typed ledger envelope), and `rtlrecipe.result.v1` (decision and artifact checksums). The attempt records embed the public proposal, evaluation, run metadata and learning contracts. Artifact references use absolute paths and SHA-256. The same paths and bytes are required for recovery. The source fingerprint binds the relevant Python, scripts, configuration, lockfile and workflows to the recorded revision.

A trial reserves its attempt ID before model inference. Evaluation records keep the oracle separate from generated RTL and distinguish proof, mismatch, inconclusive proof, timeout, error and tool absence. EQY checks the elaborated default configuration under its equivalence semantics and never substitutes simulation for proof. The interface gate checks port order, names, directions, widths, signedness and parameter defaults before proof. Other parameterizations and external protocol assumptions need their own reviewed design contracts.

A failed or unavailable formal stage prevents promotion. Generic synthesis may still produce diagnostics. Optional post-route work requires a local pass in compilation, simulation, formal and synthesis, then repeats the same gates on the worker. Matched inputs constrain the comparison to the same tool pins, library, floorplan policy, SDC and endpoint. The physical ingestion path verifies the downloaded evidence again before scoring.

## Historical records

The [historical manifest](HISTORICAL_MANIFEST.json) identifies the archival revision, source revisions, checksums, original evidence paths and availability limits. Runtime `0.2.0` starts new trials. The archived eight-family/fourteen-check protocol and 36-trial schedule retain their original identifiers and evidence bytes.
