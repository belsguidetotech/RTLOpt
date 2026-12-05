# RTLOpt / RTLRecipe working agreement

## Runtime and responsibility

Python/RTL research project; use `uv`, `pyproject.toml`, `uv.lock` and pinned
Python 3.14 for CI (.python-version). Package metadata declares Python >=3.12.
Read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
[docs/CLEANUP_AUDIT.md](docs/CLEANUP_AUDIT.md) before structural cleanup.
Reuse `rtlbaseline/` stages, process execution and reporting; do not build an
unrelated verification stack. No frontend/npm instructions apply here.

The architecture has three specialized Academy agents and one Coordinator;
these rules do not instantiate additional agents. Implement and test Designer,
Evaluator, Learner, then bounded integration, incrementally.

- Coordinator (`agents/coordinator.py`, lifecycle in `agents/run_campaign.py`):
  validate frozen context, settings, permissions and budgets; route independent
  evaluations and bounded feedback; record ancestry, repeats, decisions and
  best eligible/Pareto candidates. Fixed-budget policies consume attempts until
  exhaustion; adaptive policies may also stop for no improvement or repeats.
  Always respect explicit intervention and fail closed on integrity violations.
  Never loop unbounded.
  Do not let Designer/Learner change oracles, baselines or scoring mid-campaign.
- Designer (`agents/designer.py`): diagnose a bottleneck; state a falsifiable
  hypothesis/tradeoff; write distinct synthesizable RTL only in an isolated
  attempt directory. Record parent/hash, rationale, files and correctness risks.
  Cheap allowlisted preflight is advice, never an acceptance certificate.
  LLM/code tools write RTL; EDA tools verify and measure it.
- Evaluator (`agents/evaluator.py`, `evaluation_engine.py`, `evaluation_tools.py`):
  deterministic typed policy, input/hash/interface checks, compile, unchanged
  self-checking simulation, formal, synthesis/mapping, then authorized physical
  measurement/replay after required gates. Preserve raw logs, tool statuses,
  settings, errors and rejection reasons. An LLM cannot decide official outcomes.
- Learner (`agents/learner.py`, `learning_engine.py`): read validated passes,
  failures, inconclusive/redundant attempts; create structured lessons and
  summary.md with supporting IDs, scope, confidence and counterexamples.
  Recommend experiments to Coordinator. Never overwrite results, tests, ledger,
  adapters or scoring. Optional reflective advice is not proof or promotion.

## Immutable inputs and scientific evidence

Golden RTL, specs, testbenches, assertions, reset/clock semantics, formal
contracts, SDC, libraries/PDKs, physical settings/tool pins, experiment manifests,
baselines, raw evidence, receipts/checksums and ancestry are immutable during a
campaign. Corrections are separate reviewed changes with new baseline/hashes.
Do not move paths: receipts may bind both path and bytes. Keep baseline reports
separate from candidates. Preserve research protocols, historical status labels,
the 8-family/14-check taxonomy and frozen 36-trial schedule at the revisions in
[the historical manifest](docs/HISTORICAL_MANIFEST.json). Resume historical
runs only with their original source and evidence. New trials use versioned
experiment receipts that bind source bytes, settings and immutable inputs.

First reference fixture: `benchmarks/open_source/rtllm/counter_12/design.toml`,
`verified_counter_12.v`, `design_description.txt`, `baseline_tb.v`; physical inputs
under `physical/openroad/counter_12/`. The originating completed baseline at
`reports/baselines/rtllm/counter_12/rebuilt/baseline_report.json` is not tracked;
resolve its authorized evidence location before a reference campaign. Never
silently substitute a new local baseline or assume prior physical evidence
certifies a new candidate. Keep the runtime generalized for new RTL designs.

Simulation PASS is not formal proof. Preserve formal FAIL, PROVED, TIMEOUT,
INCONCLUSIVE, ERROR and NOT_RUN and unavailable stage status distinctions.
No physical run means no physical improvement claim. Compare identical library,
corner, SDC, workload, tool settings, floorplan policy and endpoint. Keep generic,
mapped/pre-layout and routed metrics distinct. Power needs an analysis basis;
energy/op needs representative activity, a time window and measured operations.
Never infer energy from power alone or convert missing evidence to PASS.
Formal proof holds under documented assumptions; empirical PPA is not proof of
global optimality.

## Contracts, persistence and tools

Typed contracts live in `agents/schemas.py`; preserve existing public APIs.
Record campaign/design/attempt/parent IDs, timestamps, model/provider/prompt
versions when used, source/config/candidate SHA256s, paths, stage statuses,
units/methodology, tool versions, runtimes, errors and learning references.
Persist append-only structured ledger and per-attempt candidate/proposal,
evaluation/evidence and learning/summary artifacts. Academy state alone is not
an experiment record. Retrieve targeted parsed evidence, not entire EDA logs.

Prefer direct typed Python adapters; MCP/A2A are not required internally.
Execute allowlisted argument vectors with controlled cwd, time/resource limits
and captured exit codes; never trust model-generated shell or Tcl infrastructure.
No secret access, dependency installs, external services, paid models, license
changes, commercial/HPC jobs or pushes without relevant authorization. Keep
restricted RTL/PDKs/libraries/reports and keys out of public/cloud destinations.
Learner self-modifications may only be proposed in a separate sandbox; held-out
regression checks and explicit review are required before changing active behavior.
Never automatically fine-tune or deploy a self-modification solely from a successful
training-benchmark attempt.
Do not add skills/RAG during architecture cleanup; document future boundaries.

## Development and Git safety

Inspect status/diff/branch/HEAD before edits and preserve unrelated user changes.
Use a dedicated review branch; never clean/reset broadly, force push or push main.
Check callers/imports/configs/workflows/tests and frozen snapshots before removal.
No dependency changes without demonstrated need and approval for installation.
Use descriptive conventional commits; inspect staged diff before any authorized push.

Run focused checks during edits and full checks before a multi-file merge/commit:

```bash
uv run --no-sync python -m pytest -q
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
```

`uv sync --locked --group dev` installs the locked environment only with approval.
Baseline CLI: `uv run --no-sync python -m rtlbaseline.runner <design.toml>` with
`--testbench-top`, `--success-marker` and a fresh output directory. Use optional
Liberty/physical evidence only when matching authorized resources exist.
Run applicable local EDA tests; report missing tools as SKIPPED, not success.
Add meaningful regression tests for changed contracts, gates/failures, memory
updates and stopping rules. Format Python with Ruff and avoid unrelated rewrites.

A complete first demonstration requires human-reviewed golden/baseline inputs,
a distinct isolated candidate, honest available/unavailable Evaluator results,
structured lesson/summary, a bounded second decision and traceable provenance.
Never claim correctness or PPA beyond collected evidence.
