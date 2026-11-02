# RTLOpt, Agent and Repo Working Agreement

## Mission and scope

RTLOpt is Python-based, verification-guided RTL optimization research system. Its goal is to generate alternative synthesizable Verilog implementations, preserve the specified sequential behavior, and improve power, performance, area (PPA), and eventually energy per operation using reproducible EDA feedback. 

The intended architecture contains **three specialized Academy agents** (Designer, Evaluator, Learner) and **one RTLOpt Coordinator**. This file defines their roles, permissions, quality gates, and repository conventions. It does **not** instantiate agents: the implementation belongs in `agents/*.py`, and model/tool settings belong in `agents/config.yaml`. Academy provides asynchronous actions, handles, exchanges, and agent lifecycle management; the RTLOpt Coordinator owns optimization policy.

Work incrementally. Implement and test the Designer first, then the Evaluator, then the Learner, and finally exercise their bounded integration loop.

## Repo and runtime

- Language: Python >=3.14, with Verilog RTL and EDA scripts.
- Python environment and dependencies: `uv`, `pyproject.toml`, `uv.lock`.
- Quality checks: Ruff and pytest; existing CI lives under `.github/workflows/`.
- Reference evaluation: Icarus Verilog (`iverilog`, `vvp`), Yosys/ABC, and OpenROAD artifacts; commercial EDA adapters are authorization-dependent integrtions.
- Existing evaluation implementation: `rtlbaseline/` (especially `rtlbaseline/runner.py` and `rtlbaseline/reports.py`). Reuse this code instead of creating an unrelated simulator or reporting stack.
- Agent skeletons: `agents/coordinator.py`, `agents/designer.py`, `agents/evaluator.py`, `agents.learner.py`, `agents/schema.py`, `agents/config.yaml`, and `agents/prompts/`.
- Unit tests: `tests/`; add agent tests under `tests/` as agents are implemented.
- Design/physical inputs: `benchmarks`, `physical/`; baseline evidence: `reports/`.

## Frozen first benchmark: RTLLM `counter_12`

Use this benchmark to validate the first complete agent cycle:
- Golden RTL:  `benchmarks/open_source/rtllm/counter_12/verified_counter_12.v`
- Behavioral specification: `benchmarks/open_source/rtllm/counter_12/design_description.txt`
- Design manifest: `benchmarks/open_source/rtllm/counter_12/design.toml`
- Regression testbench: `benchmarks/open_source/rtllm/counter_12/baseline_tb.v`
- Completed baseline evidence on the originating development machine:
    `reports/baselines/rtllm/counter_12/rebuilt/baseline_report.json`.
    This generated file is **not currently committed on `main`**; resolve its authorized local or artifact-store location before launching an agent run.
- Physical configuration: `physical/openroad/counter_12/`.

The baseline is a **reference measurement**, not an agent optimization result. The completed baseline reports physical PPA, but do not assume that candidate formal equivalence, activity-grounded energy per operation, or commercial EDA flows are already implemented. A missing or inconclusive result must never be silently converted to `PASS` or `PROVED`.

Treat golden RTL, specifications, testbenches, assertions, clock/reset behavior, SDC, library/PDK files, physical settings, and baseline reports as immutable during an optimization campaign. A proposed correction to an input is a separate reviewed change, requiring a new baseline and new hashes.


## Agent contracts

### Coordinator - orchestration and experiment policy

**Implementation:** `agents/coordinator.py`; deterministic control flow first, optionally aided by an LLM planner. Use Academy's `Manager` to launch agents and agent handles to invoke their actions. The Academy Manager handles lifecycle; then RTLOpt Coordinator makes optimization decisions.

Responsibilities:

1. Validate the design manifest, reference hashes, baseline report, constraints, objective, model/tool permissions, and experiment budget before beginning.
2. Select an optimization hypothesis and ask the Designer for a candidate.
3. Submit that candidate to an **independent** Evaluator and preserve all results. 
4. Ask the Learner to digest both passes and failures; feed a bounded, relevant strategy summary into the next Designer request.
5. Maintain candidate ancestry, a Pareto set or explicitly defined objective, best eligible candidate, iteration count, EDA-run count, and wall-clock budget.
6. Promote a candidate only when the required correctness gates and physical feasibility constraints have passed under comparable settings.
7. Stop on budget exhaustion, no improvement, repeated candidates, or explicit operator intervention. Never run an unbounded autonomous loop.

The Coordinator must not allow the Designer or Learner to modify the Evaluator's oracle, baseline, success criteria, or scoring policy mid-campaign.

### Agent 1 - RTL Designer

**Implementation:** `agents/designer.py`; a configurable code/reasoning LLM. Inputs include golden/current RTL, specification, manifest, relevant baseline and candidate PPA statistics, timing/power bottlenecks, and prior lessons.

Responsibilities:

1. Diagnose a concrete structural, timing, area, or switching bottleneck.
2. State one falsifiable optimization hypothesis and its expected tradeoff.
3. Generate a distinct, synthesizable candidate `.v` or `.sv` **in an isolated per-attempt directory**, without altering the golden/reference files.
4. Record parent ID/hash, candidate hash, transformation category, rationale, changed files, and possible correctness risks.
5. Optionally call allowlisted cheap preflight tools (parsing, lint, compile, quick synthesis). Preflight is not an acceptance certificate.

The LLM or a restricted coding/file-edit tool **writes RTL**. EDA tools do not generate the RTL; they compile, verify, synthesize, or measure the candidate. Candidate edits may not alter testbenches, constraints, specifications, gold modules, EDA scripts, or measurement settings.

**Output:** a typed `CandidateProposal` and immutable candidate RTL artifact.

### Agent 2 - Evaluator

**Implementation:** `agents/evaluator.py`; deterministic Python is sufficient for core verification and PPA. An optional LLM may explain failures but cannot decide the official outcome. Reuse and extend `rtlbaseline/` through a candidate-aware adapter; do not duplicate its reports or process execution.

Run the configured gates in cost-aware order:

1. File/hash/interface checks, elaboration, and compilation.
2. Self-checking functional simulation with unchanged reference behavior.
3. Formal/sequential equivalence against the frozen reference, when available.
4. Generic synthesis and matched-library technology mapping.
5. Physical area/timing/power through a configured, licensed backend, after required correctness gates succeeed.
6. A strictly like-for-like comparison and complete evidence serialization.

Formal `FAIL`, `PROVED`, `TIMEOUT`, `INCONCLUSIVE`, and `NOT_RUN` are distinct. Simulation PASS alone is not a formal proof. If formal is not yet integrated, label the candidate as test-passing, **not formally verified**. If physical PPA is not run, do not claim a physical improvement.

Compare only results obtained with the same technology library/PDK, corner, tool settings, SDC, workload, floorplan policy, and implementation endpoint. Keep mapped/pre-layout area distinct from placed/routed area. Power must include its analysis basis; energy per operation requires representative switching activity, an explicit time window, and a measured operation count. Never infer energy from a power value alone.

**Output:** typed `EvaluationResult`, candidate report JSON, tool status, raw logs, hashes, artifacts, and an explicit reason for rejection or eligibility.


### Agent 3 - Iterative Learner

**Implementation:** `agents/learner.py`; a configurable reasoning LLM with read-only access to validated evaluation evidence and experiment history.

Responsibilities:

1. Analyze successful, failed, inconclusive, and redundant attempts.
2. Correlate hypotheses, RTL diffs, tool logs, counterexamples, and measured PPA.
3. Record reusable strategies with scope, supporting run IDs, constraints, confidence, and counterexamples; avoid unsupported generalizations.
4. Write a human-readable `summary.md` and structured `LearningRecord` for reproducible strategy retrieval.
5. Recommend the next experiment to the Coordinator, not bypass the Evaluator.
6. Optionally **propose** prompt/skill/code changes for controlled self-improvement. A separate coding-agent sandbox may draft them, but regression/held-out tests and explicit review are required before changing active agent behavior.

Never let the Learner overwrite past results, reference tests, scoring rules, EDA adapters, or the experiment ledger. Do not automatically fine-tune or deploy a self-modification based only on a successful training-benchmark attempt.


## Typed messages, memory, and reproducibility

Define explicit serializable contracts in `agents/schemas.py` before connecting agents: `CampaignConfig`, `DesignContext`, `CandidateProposal`, `EvaluationResult`, `LearningRecord`, and `OptimizationOutcome` (names may be adjusted consistently during implementation). Each run should include:

- `campaign_id`, `design_id`, `attempt_id`, `parent_candidate_id`, timestamps;
- model/provider identifier and prompt/strategy version when an LLM is used;
- reference/candidate/configuration SHA-256 hashes and artifact paths;
- verification and EDA stage statuses, including non-run and timeout states;
- technology, tool versions, workload, power methodology, and metric units;
- runtime, errors, candidate disposition, and learning references.

Persist history in an append-only structured ledger (JSONL or SQLite plus content-addressed artifacts), with per-run `summary.md` derived from it. Academy instance state and messages alone are not the scientific experiment record; crashes and restarts must not erase provenance. Do no inject entire EDA logs into every LLM prompt-retrieve targeted, parsed evidence instead.

Suggested run layout (create during implementation):

```text
experiments/<campaign_id>/<attempt_id>/
    candidate.v
    proposal.json
    evaluation.json
    summary.md
    evidence/
```

Keep baseline evidence in `reports/baselines/` separate from candidate runs. The final bundle contains the best **eligible** RTL, verification evidence, PPA report, exact settings and hashes, and the optimization history. A formal proof is valid only under its documented assumptions; PPA is empirical evidence, not proof of global optimality.

## Tools and security boundaries

- Use direct, typed Python adapters to existing EDA stages first. MCP is an optional external tool interface, not required for internal Academy calls. A2A is unnecessary until RTLOpt collaborates with independently deployed agent systems.
- Execute EDA commands from allowlisted argument vectors with controlled working directories, resource/time limits, and captured exit codes; never execute an arbitrary LLM-produced shell string or unreviewed Tcl as trusted infrastructure. 
- No agent may read secrets, alter EDA licenses, install dependencies, push code, contact outside services, or run expensive commercial/HPC jobs without the relevant authorization.
- Do not commit or transmit proprietary RTL, confidential reports, PDKs, standard-cell/I/O/memory libraries, API keys, license files, or customer data to public repositories or unapproved cloud models. Use approved local or institutional execution for restricted data.
- Preserve unrelated worktree changes. Inspect status and diff before staging; do not use destructive cleanup commands or broad resets.

## Development commands and change policy

Run from the repo root with the existing `uv` environment:

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
```

The baseline CLI is `uv run python -m rtlbaseline.runner <design.toml>` plus its required `--testbench-top` and `--success-marker` options. Supply a Liberty file and optional physical artifact only when the matching EDA resources exist. Do not fabricate successful OpenROAD, commercial, formal, or energy results if the tools or reference inputs are unavailable.

Prefer focused tests and lint checks while editing a single module. Before a multi-file merge or commit, run the full Python checks above plus relevant EDA integration tests on an available host. Add tests for each new agent contract, gate transition, failure state, memory update, and orchestration stopping rule. Format Python with Ruff, preserve existing typed APIs, avoid unrelated rewrites, and use descriptive conventional commits. Review `git diff --cached` before any push; pushing or changing protected data requires explicit authorization.

## Definition of done for the first agent demonstration

1. `counter_12` golden inputs and baseline report are loaded and human-reviewed.
2. The Designer generates at least one **distinct** candidate in isolation.
3. The Evaluator performs the actually available gates and records honest status for every unavailable or inconclusive stage.
4. The Learner writes a structured lesson and `summary.md` from that evaluation.
5. The Coordinator executes a bounded second decision using the recorded lesson.
6. Every candidate, report, command configuration, and outcome is traceable; no correctness or PPA claim exceeeds the evidence collected.

You are a multi-agent system for optimizing RTL.
You have 3 subagents and 1 orchestration agent.
Subagent 1: you are a Designer agent. You analyze current RTL report on functional correctness, PPA and energy efficiency. You refer to chip specs. You find the bottlenecks and problems in current RTL. You propose new RTL design and generate Verilog code.
Subagent 2: you are an Evaluator agent. You automatically complete functional, PPA and energy tests for new RTL design generated from Subagent 1. You complete tests step by step, record problems and results and generate reports.
Subagent 3: you are a Learner agent. You study from historical runs including successful runs and failed runs. You propose optimization strategy for this system and viable implementations.
Ochestration agent: you are the manager of three subagents in the system. You implement them sequentially and implement optimization strategy provided from subagent 3 if you have tested and verified them in sandbox environment.
# AGENTS.md

## Setup Commands

- Install dependencies: `npm install` (or `pnpm install`, `yarn install`)
- Start development server: `npm run dev`
- Run tests: `npm test`
- Build for production: `npm run build`

## Code Style

- Language: TypeScript with strict mode enabled
- Formatting: Prettier with single quotes, no semicolons
- Linting: ESLint with the recommended configurations

## Testing

- Run unit tests: `npm run test:unit`
- Run integration tests: `npm run test:integration`
- View coverage: `npm run test:coverage`

## Project Structure

- Source code: `src/`
- Components: `src/components/`
- API routes: `src/routes/api/`
- Utilities: `src/lib/utils/`
- Styles: `src/styles/`
- Tests: `__tests__/` (co-located with source files)

### Key Files

- Entry point: `src/index.tsx`
- App configuration: `src/App.tsx`
- API client: `src/lib/api/client.ts`
- Theme: `src/lib/theme/`


## Do

- Use functional components with hooks (see `src/components/Button.tsx` for example)
- Use the design system components from `@acme/ui`
- Put tests next to the files they test with `.tests.tsx` extension
- Use the API client from `scr/lib/api/clients.ts` for HTTP requests
- Follow the component structure shown in `src/components/Form/`

## Don't

- Use class components (legacy code in `src/legacy/` should not be copied)
- Add new dependencies without team approval
- Hardcore colors or styling-use tokens from the theme
- Create new utility files without checking `src/lib/utils` first
- Modify files in `src/config/` without explicit permission

## Commands

### File-scoped (preferred)

- Type check single file: `npx tsc --noEmit --project tsconfig.json`
- Format single file: `npx prettier --write <path>`
- Lint single file: `npx eslint --fix <path>`
- Test single file: `npx vitest run <path>`

### Project-wide (when needed)

- Full type check: `npm run typecheck`
- Full build: `npm run build`
- All tests: `npm test`
- Full lint: `npm run lint`

### Testing Commands

- Run all tests: `npm test` (runs Vitest suite)
- Run single test file: `npm test -- src/utils/formatters.test.ts`
- Run tests matching pattern: `npm test -- -t "should format currency"`
- Watch mode for development: `npm test:watch`
- Generate coverage report: `npm run test:coverage`

### When to Use Which

Always use file-scoped commands for single-file changes. Use project-wide commands only when explicitly requested or when changes might affect multiple files.

/repository-root/
|-- AGENTS.md # Project-level guidance
|-- package.json 
|-- packages/
|  |-- frontend/
|  |  |-- AGENTS.md # Frontend-specific rules
|  |  |-- package.json
|  |  |-- src/
|  |-- backend/
|  |  |-- AGENTS.md # Backend-specific rules
|  |  |-- package.json
|  |  |-- src/

# ~/.codex/AGENTS.md

## Global Working Agreements

- Always run `npm test` after modifying JavaScript/TypeScript files
- Prefer `pnpm` over npm or yarn when installing dependencies
- Ask for confirmation before adding new production dependencies
- Use conventional commit messages for all changes
- Always run linting before committing

## Available Skills

The following skills are available for this project:

- **Data Analysis**: Use for CSV analysis and visualization tasks
- **API Documentation**: Use when working with our REST API endpoints
- **Testing Patterns**: Use when writing or updating tests

## Skill Configuration

Load skills automatically for relevant tasks. The agent will determine which skill applies based on the current task context.

### Skill Locations

- Project skills: `/.skills/`
- User skills: `~/.skills/`
- System skills: (built-in)

## Good Examples

- Forms: follow `src/components/forms/SearchForm.tsx`
- Data tables: follow `src/components/tables/UserTable.tsx`
- API integration: follow `src/lib/api/requests.ts`
- State management: follow `src/lib/state/auth.ts`

## Anti-Patterns to Avoid

- Avoid patterns from `src/legacy/` (outdated approaches)
- Avoid direct API calls in components (use the API layer)
- Avoid styled-components (use our design system instead)

## Security

### Allowed Operations Without Confirmation

- Read files within the project
- Run linting and type checking
- Execute test suites

### Requires Explicit Confirmation

- Installing new packages
- Modifying environment variables
- Running database migrations
- Pushing changes to any branch
- Accessing credentials or secrets

### Protected Resources

- Never modify files in `src/config/secrets/`
- Never commit credentials or API keys
- Always use the secrets service for sensitive data

## Dev environment tips

- Use `pnpm dlx turbo run where <project_name>` to jump to a package instead of scanning with `ls`
- Run `pnpm install --filter <project_name>` to add the package to your workspace so Vite, ESLint, and TypeScript can see it
- Use `pnpm create vite@latest <project_name> -- -- template react-ts` to spin up a new React + Vite package with TypeScript checks ready
- Check the name field inside each package's package.json to confirm the right name-skip the top-level one

## Testing instructions

- Find the CI plan in the .github/workflows folder.
- Run `pnpm turbo run test --filter <project_name>` to run every check defined for that package.
- From the package root you can just call `pnpm test`. The commit should pass all tests before you merge
- To focus on one step, add the Vitest pattern: `pnpm vitest run -t "<test_name>"`
- Fix any test or type errors until the whole suite is green
- After moving files or changing imports, run `pnpm lint --filter <project_name>` to be sure ESLint and TypeScript rules still pass
- Add or update tests for the code you change, even if nobody asked

## PR instructions

- Title format: [<project_name] <Title>
- Always run `pnpm lint` and `pnpm test` before committing
