# RTLRecipe architecture

Verified against `a049074e674b322a82a27d306bbe3f1bf1f7865b` and the local cleanup
branch. This is a map of code behavior, including dormant paths. Source files,
policy, pins, benchmark inputs and research evidence retain their prior bytes.
Cleanup changes documentation and removes three confirmed obsolete text/backup
files; it does not redesign the optimization algorithm.

## Before (tracked tree, grouped)

```text
RTLOpt/                               # 1,163 tracked files at audited HEAD
├── README.md                         # prototype CLI names absent; local edits also exist
├── AGENTS.md                         # RTL policy mixed with frontend templates
├── pyproject.toml / uv.lock           # authoritative Python dependencies
├── requirements.txt                  # invalid dependency file containing curl/JSON
├── agents/                           # Academy + shared deterministic engines
│   ├── run_campaign.py / coordinator.py
│   ├── designer.py / evaluator.py / learner.py
│   ├── evaluation_engine.py / evaluation_tools.py / learning_engine.py
│   ├── schemas.py / context.py / candidate_{validation,handoff}.py
│   ├── inference/ / ppa_{policy,prompts}.py / provenance.py
│   ├── physical_*.py / local_learning_replay.py / rtl_novelty.py
│   ├── reflective_learner.py / reflective_learner.py.bak
│   ├── run_designer.py / smoke_designer.py / toolchain_preflight.py
│   ├── tool.py / rtlbaseline_adapter.py # broken dormant schemas, frozen source refs
│   ├── cvdp_adapter.py                # optional dataset stub, undeclared datasets
│   └── prompts/*.md / config.yaml     # empty fingerprint inputs / partial config
├── rtlbaseline/                      # independent reusable EDA implementation
│   ├── runner.py / config.py / reports.py
│   ├── stages/                       # compile / sim / formal / synth; empty power placeholder
│   ├── backends/                     # process runner / ORFS / restricted adapter + empty vendor placeholders
│   ├── datasets/                     # empty local.py / openrtlset.py compatibility placeholders
│   └── cli.py                        # empty fingerprint input, not a CLI
├── benchmarks/ / configs/ / physical/ # frozen manifests, oracles, pins, SDC, candidates
├── baseline.v / reports/              # used legacy fixture / historical report
├── research/                         # protocol, runtime, reporting AND frozen evidence
│   ├── benchmark_harness.py / trial_executor.py / trial_runtime.py
│   ├── design_lab.py / collect.py / *_report.py / specialized audit utilities
│   ├── protocols/ / docs/ / inventory/ / templates/
│   └── results/ / onboarding/ / frozen/ / audits/ / closeouts/
├── scripts/                          # environment + physical CLI adapters
├── tests/                            # 75 tracked Python test modules
├── .github/workflows/                 # 12 distinct CI / physical / research workflows
└── skills/SKILLS.md                   # unrelated, unconnected CSV template
```

## After (same runtime boundaries, explicit maintenance map)

```text
RTLOpt/
├── README.md                         # verified setup / modes / CLIs; user notes preserved
├── AGENTS.md                         # concise Python/RTL and immutable-evidence rules
├── pyproject.toml / uv.lock           # unchanged dependency contract; obsolete requirements removed
├── docs/
│   ├── ARCHITECTURE.md / ARCHITECTURE.mmd
│   ├── MODULE_MAP.csv                # module interfaces, callers, tests, external dependencies
│   ├── CLEANUP_AUDIT.md              # decisions, deferred risks, checks
│   └── CLEANUP_TRACKED_TREE.txt       # complete original tracked path inventory
├── agents/                           # unchanged; obsolete .bak removed
│   ├── run_campaign.py / coordinator.py # bounded Academy lifecycle / policy
│   ├── designer.py                   # candidate and inference provenance
│   ├── evaluator.py -> evaluation_engine.py -> evaluation_tools.py
│   ├── learner.py -> learning_engine.py / optional reflective_learner.py
│   ├── schemas.py / context.py / candidate_{validation,handoff}.py
│   ├── inference/ / ppa_*.py / provenance.py / rtl_novelty.py
│   ├── physical_*.py / local_learning_replay.py
│   ├── run_designer.py / smoke_designer.py / toolchain_preflight.py
│   └── tool.py / rtlbaseline_adapter.py / cvdp_adapter.py / prompts/ / config.yaml
│                                      # retained dormant / partially declarative compatibility paths
├── rtlbaseline/                      # unchanged shared EDA: runner/config/reports/stages/backends
│   └── cli.py / datasets/openrtlset.py # retained empty fingerprint inputs, not active interfaces
├── benchmarks/ / configs/ / physical/ # unchanged research inputs / settings / candidates
├── baseline.v / reports/              # unchanged used fixture and historical evidence
├── research/                         # unchanged protocols / trial runtime / reports / frozen records
├── scripts/                          # unchanged typed environment and physical adapters
├── tests/ / .github/workflows/        # unchanged regressions and distinct workflow contracts
└── [PLANNED skills / KB / RAG]        # no subsystem installed; CSV template removed
```

The trees abbreviate submodules, not evidence contents. See the full original
tracked inventory and CSV for exact paths. Untracked local experiments/paper and
operator scripts remain outside the tracked cleanup and are not relocated.

## End-to-end pipeline

```mermaid
flowchart TD
  I["Frozen manifest / RTL / spec / constraints / oracle"] --> X["Context + hashes + measured baseline"]
  P["Toolchain pins / evaluation policy / budgets"] --> X
  X --> C["Academy campaign: bounded Coordinator"]
  X --> T["Research trial_executor + trial_runtime: preregistered budgets / resume"]
  T --> D["Designer: model hypothesis + isolated candidate / proposal"]
  C --> D
  D --> V["Trusted handoff + candidate integrity / preflight"]
  V --> E["Independent Evaluator / EvaluationEngine"]
  E --> A["CandidateToolAdapter -> rtlbaseline stages / run_tool"]
  A --> G["Compile + self-checking simulation + EQY formal + synthesis"]
  G --> M["Optional trusted-Liberty mapping: pre-layout metrics"]
  G -->|"required gates incl formal pass + explicit approval"| O["Optional PhysicalAutomation: local reverify / publish / dispatch"]
  O --> B["Pinned paired ORFS / OpenROAD backend"]
  B --> R["Raw artifacts + run receipts -> independent physical_evidence replay"]
  R --> S["physical_selection: formal + comparable settings + Pareto rules"]
  S --> L["Deterministic LearningEngine: evidence-bound record / summary"]
  E --> L
  L --> F["Optional reflective model advice"]
  F --> C
  L --> C
  L --> T
  E --> H["Append-only ledgers / hashes / evaluations / learning"]
  R --> H
  T --> H
  C --> H
  H --> Q["research.collect / audited receipt reporting / 14-check exports"]
  C --> Z["Stop: best eligible RTL if any + reports / trace; otherwise no eligible result"]
  S --> Z
  G -->|"failure / missing proof / timeout"| N["Rejected or inconclusive evidence; no physical promotion"]
  N --> H
  N --> L
  U["PLANNED skills / verified KB / RAG"] -.->|"read-only versioned advice only"| D
  U -.-> F

```

The research executor and Academy campaign are two execution shells over shared
engines. Research additionally owns preregistration, trial identities, budgets
and fail-closed resume; replacing it with an Academy CLI loop would lose those
semantics. `design_lab` is an exploratory onboarding/export shell and is not a
prospective research cohort. The actual evaluation ordering/gating is policy
controlled; a failed or unavailable stage can leave later stages NOT_RUN.

## Modules and trust boundaries

| Owner / concrete modules | Reads / inputs | Writes / outputs and state | Dependencies / authority |
|---|---|---|---|
| Operator input: `rtlbaseline/config.py`, `agents/context.py` | Design TOML, RTL/spec/oracle/constraints/workload, existing baseline | Typed immutable context and SHA256 references | Local files; baseline is a reference measurement |
| Coordinator: `agents/run_campaign.py`, `agents/coordinator.py` | Context, EvaluationPolicy, candidate history, verified feedback, iteration ceiling | Append-only campaign JSONL decisions, candidate ancestry, bounded outcomes; physical attachments | Academy Manager/handles own lifecycle; Coordinator owns policy |
| Designer: `agents/designer.py`, `run_designer.py`, `inference/client.py` | Frozen RTL/spec, baseline, bounded feedback and configured model/policy | Isolated candidate RTL, proposal.json, metadata, inference request/response evidence | Hosted OpenAI-compatible or local vLLM/legacy model route; opt-in model execution |
| Trusted handoff: `candidate_handoff.py`, `candidate_validation.py` | Untrusted proposal, trusted context/oracle/policy | EvaluationRequest and validated paths/hashes | Reject escapes, changed references or inconsistent top metadata; elaboration/formal enforce RTL compatibility |
| Evaluator: `evaluator.py`, `evaluation_engine.py`, `evaluation_tools.py` | Typed request and immutable candidate/reference inputs | New evaluations/<id>/evaluation.json, stage logs, raw status, formal evidence, metrics, disposition | Delegates EDA to rtlbaseline, never LLM verdicts |
| EDA: `rtlbaseline/backends/base.py`, `stages/*.py`, `runner.py`, `reports.py` | Manifest/DesignConfig, explicit args, tool paths, optional Liberty/artifacts | Commands/exit codes/logs, hashes, compile/sim/formal/synthesis/mapping/baseline reports | Icarus/vvp, EQY/Yosys engines, Yosys/ABC; controlled cwd/timeouts |
| Physical: `agents/physical_automation.py`, `scripts/physical/*.py`, `rtlbaseline/backends/orfs_pair.py` | Verified local proposal, approved repo/branch/workflow, pins | Session/job/publication/dispatch/download receipts and paired artifacts | Optional Git/GitHub/ORFS work; explicit authorization; no launch in routine cleanup |
| Independent replay: `physical_evidence.py`, `physical_selection.py`, `physical_feedback.py` | Raw paired evidence and pins, run identity, hashes, formal eligibility | Validated comparison, Pareto classification and attached feedback | Re-parses evidence rather than trusting summary JSON; no settings drift |
| Learner: `learner.py`, `learning_engine.py` | Hash-validated proposal/evaluation; pass/fail/inconclusive evidence | Exclusive learning/<evaluation_id>/learning.json and summary.md; bounded feedback | Read-only analysis, no EDA rerun or source mutation |
| Optional reflection: `reflective_learner.py`, `ppa_policy.py` | Validated deterministic findings and strategy context | Audited next-hypothesis advice/receipts or deterministic fallback | Model advice cannot promote or redefine scoring |
| Research: `benchmark_harness.py`, `trial_executor.py`, `trial_runtime.py` | Frozen plan/config/resources and engines | Preregistrations, trial ledgers/receipts, reservations, persisted resume state | Audited capped experiments; ambiguous side effects block blind replay |
| Reporting: `research/collect.py`, `generalization_evidence.py`, `dac_report.py`, `design_lab.py` | Hash-matched evaluations/physical comparisons/receipts | Auditable records/tables/figures/14-check exports | No invention of missing outcomes; historical and prospective data remain separate |

[MODULE_MAP.csv](MODULE_MAP.csv) covers individual modules, public symbols,
Python imports/dependencies, callers, tests and cleanup actions. Static caller
lists do not identify external consumers; dormant modules remain documented.

## Execution, persistence and unsupported claims

- `python -m agents.run_campaign` without `--execute` validates configuration;
  optional toolchain preflight can invoke version checks. It requires a valid
  supplied baseline. `--execute` launches agents; physical work needs additional
  explicit approval flags. Generic campaigns do not enforce trial monetary caps.
- `python -m rtlbaseline.runner` actually runs reference compile/sim/synthesis;
  it does not automatically prove a candidate. Optional mapping is pre-layout.
- `python -m research.design_lab prepare` measures/admit-checks a local baseline;
  `execute` may spend; `report` exports evidence and all 14 check statuses.
- `python -m research.trial_executor --dry-run` writes preregistration/blocker
  evidence without inference/EDA. `--execute` requires resource authorization.
  Frozen cohort CLI design choices intentionally remain compatibility-specific.
- `agents/smoke_designer.py` and `run_designer.py` may load/call models. They are
  not routine offline `--help` checks. `rtlbaseline/cli.py` is not a supported CLI.
- Default EvaluationPolicy enables validation, compile, simulation, formal and
  generic synthesis, requiring compile/simulation/formal. EQY absence is an
  unavailable raw result, not proof. A model never proves equivalence.
- `ELIGIBLE` under default policy need not mean routed improvement. Mapped
  comparability and physical Pareto selection are separate. Physical ingestion
  requires local formal proof, passing compile/simulation and complete pinned
  artifact inputs; optional physical stage replays measurements rather than
  directly placing/routing inside EvaluationEngine.
- Mapped standard-cell area, routed area/timing, estimated default-activity power
  and activity-grounded energy/op are distinct endpoints. Missing DRC, coverage,
  activity or operation counts remain unavailable; routed completion alone is
  not DRC proof. Preserve TIMEOUT/INCONCLUSIVE/NOT_RUN/UNAVAILABLE distinctions.

Typical campaign persistence (actual candidate-centric layout):

```text
<output>/
├── <campaign_id>.jsonl                # Coordinator events (see coordinator.py)
└── <candidate_id>/
    ├── candidate.v / proposal.json    # candidate extension/files may vary
    ├── evaluations/<evaluation_id>/evaluation.json + evidence/
    ├── learning/<evaluation_id>/learning.json + summary.md
    └── reflections/                  # optional model-advice receipts
```

Physical sessions and trial receipts add separate directories; preserve original
paths as well as hashes. Research source snapshots include Python, workflows,
configs, scripts and empty prompt Markdown, so deleting an unused placeholder
can invalidate resume. Keep `research/results`, `onboarding`, `frozen`, `audits`,
`closeouts`, inventory, formal contracts and pins intact. See the audit for
broken dormant adapters and deliberately deferred cleanup.

## New designs and future integration

Supply a manifest accepted by `rtlbaseline/config.py` with RTL file list,
specification, self-checking oracle and relevant constraints/workload. Exploratory
`design_lab` supports explicit `[verification].testbench_top` and `success_marker`
for new designs, with reviewed `physical_pins` when needed. Candidate validation
and physical contracts impose additional restrictions; complex multi-file RTL
may need separate backend work. Existing historical default tables are retained,
not a requirement to encode future designs into the optimizer.

Skills/verified knowledge/RAG are **PLANNED**. The future integration point is
bounded, versioned read-only strategy retrieval before Designer requests or
optional reflection. Record retrieval IDs/hashes and supporting evaluations;
never grant it mutation of oracles, scoring, raw evidence or automatic promotion.
No skill subsystem or additional dependency is introduced by this cleanup.
