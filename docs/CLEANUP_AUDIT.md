# Cleanup audit

Audited source: `a049074e674b322a82a27d306bbe3f1bf1f7865b` on
`fix/dac-d-reconcile-directory`, 2026-11-20. Review branch:
`refactor/rtlrecipe-architecture-cleanup`. This is a documentation-led cleanup,
not a runtime or scoring rewrite.

## Scope and method

Before edits: captured `git status --short`, branch, HEAD and all 1,163 tracked
paths. [Full original tracked tree](CLEANUP_TRACKED_TREE.txt). Read project rules,
README, pyproject/lock, CI, manifests and relevant tests; inspected Python AST
imports/public symbols across all tracked Python and reviewed runtime, research,
workflow and adapter boundaries. Cross-checked with `git grep`/`rg`, frozen
preregistration references, CLI help, core imports and the full test suite.
The module map includes code, configuration, workflows, fixtures and evidence.
Absence of an import is not proof of removability: module execution, workflows,
external users and scientific source snapshots also matter.

The initial working tree had a modified README and untracked `.codex/`,
`.staging/`, checksum files, local testing/phase documents, `d-authorization.json`,
`experiments/`, `paper/`, a physical candidate, `script.md`, `scripts/run_paper36.sh`
and `spec`. These are user-owned and were not deleted, staged or executed.
The pre-existing README additions are retained verbatim in a labeled local-notes
section; review them separately before publishing. No credentials or local
notes are copied into these audit deliverables. Original README bytes/status
were also retained in a local temporary audit snapshot, outside the repository.

Tracked sizes below use HEAD blobs, not working-copy/generated directory sizes.

| Group | Files | Bytes |
|---|---:|---:|
| `.github` | 12 | 88,864 |
| `(root)` | 9 | 391,434 |
| `agents` | 35 | 321,288 |
| `benchmarks` | 22 | 29,201 |
| `configs` | 17 | 14,803 |
| `physical` | 21 | 16,873 |
| `reports` | 1 | 1,148 |
| `research` | 939 | 6,062,321 |
| `rtlbaseline` | 20 | 86,079 |
| `scripts` | 11 | 34,524 |
| `skills` | 1 | 1,439 |
| `tests` | 75 | 506,430 |

## Actual active and dormant boundaries

[MODULE_MAP.csv](MODULE_MAP.csv) lists public symbols, interface inputs/outputs,
Python dependencies, source callers, workflow references and tests. Caller
search is static evidence, not a promise about external consumers. `UNKNOWN`
means not established as an active runtime dependency; it does not authorize
removal. `UNUSED_CANDIDATE` likewise retains historical compatibility obligations.

- Active Academy route: `agents/run_campaign.py` -> Coordinator -> Designer,
  Evaluator/EvaluationEngine/CandidateToolAdapter and Learner/LearningEngine.
- Active scientific route: `research/trial_executor.py` -> `trial_runtime.py`
  directly composes the same engines under preregistered budgets and receipts.
  It is not a duplicate Academy lifecycle implementation to delete.
- `research/design_lab.py` prepares a measured local baseline and exports all
  14 checks; its execute subcommand opts into a bounded exploratory campaign.
- Physical publication/dispatch, local re-verification, artifact replay,
  selection and Learner attachment are distinct trust boundaries.
- `agents/config.yaml` is partly declarative: runner reads Designer defaults;
  evaluator/energy/learner YAML blocks are not proof those stages execute.
  Campaign CLI and typed policy actually select gates. Runtime prompts live in
  Python, not the empty Markdown placeholders.
- Commercial vendor files `cadence.py`, `synopsys.py`, `siemens.py`,
  `yosys.py` and `stages/power.py` are empty placeholders; the restricted
  `eshop_cadence_baseline.py` adapter is separate and environment-dependent. Their existence never certifies licensed execution or energy.
- `baseline.v` is LEGACY_USED by `tests/test_baseline.py`; root
  `reports/baseline_report.json` is historical evidence. Keep both.

## Changes and removal decisions

| Exact path | Evidence / dependencies / behavior at risk | Action and confidence | Protection |
|---|---|---|---|
| `README.md` | Tracked quickstart named absent `veri.py`/`simulate.py`, incorrect future-only agent/formal claims, and malformed requirements install; local additions exist | Replace tracked prototype narrative, retain user additions; high | Supported module imports/help; local baseline/dry validation |
| `requirements.txt` | Contains one dependency and executable curl/JSON text; no tracked caller outside old README (`git grep`); pyproject/lock and CI use uv | Delete obsolete install file and obsolete request example; high | Lock/pins unchanged; full suite and core imports |
| `AGENTS.md` | Mixed hardware rules and unrelated npm/frontend templates; incorrect singular schema/skeleton references | Rewrite concise Python/RTL contract while preserving hardware/evidence restrictions; high | Manual policy comparison; no runtime changes |
| `agents/reflective_learner.py.bak` | Older tracked backup, no source/workflow/test/frozen-manifest references; active `.py` differs and has tests; recoverable at audited HEAD | Delete only backup; high | `test_reflective_learner.py`, `test_reflective_campaign_cli.py`, full suite |
| `skills/SKILLS.md` | Generic CSV template references nonexistent example/scripts trees; no tracked inbound caller; not an RTL runtime integration | Delete unrelated template; high | Tracked caller/fingerprint search, full suite; no new skills/RAG |
| `docs/ARCHITECTURE.md`, `docs/ARCHITECTURE.mmd` | No existing authoritative module/flow map | Add current vs cleaned map and optional-stage boundaries | CLI/import checks, link/CSV checks |
| `docs/MODULE_MAP.csv`, `docs/CLEANUP_AUDIT.md`, `docs/CLEANUP_TRACKED_TREE.txt` | Missing maintenance inventory | Add audit and original tracked-path inventory | Cross-check tracked source inventory |

## Deferred changes (no removals or runtime consolidation)

| Exact path / group | Code-search and dependency evidence | Risk / disposition | Future protection needed |
|---|---|---|---|
| `agents/tool.py` | Imports absent `VerificationResult`; no active Python callers, but exact path/hash in DAC and rehearsal preregistrations | Broken dormant scaffold; keep, high confidence | Explicit public compatibility decision and new source identity |
| `agents/rtlbaseline_adapter.py` | Imports absent `ToolRunResult`/`VerificationResult`; active engine uses `evaluation_tools.py`; older EQY direction policy differs; frozen hash entries | Do not merge differing verification semantics; keep | Adapter migration and equivalence-policy regression tests |
| `agents/cvdp_adapter.py` | No active caller; imports undeclared `datasets`, construction downloads data; frozen hash entries | Optional dataset stub, excluded from core; keep | Separate optional benchmark integration, approved dependency/network policy |
| `rtlbaseline/datasets/local.py`, `rtlbaseline/datasets/openrtlset.py` | Empty source files included in source snapshots | Keep compatibility placeholder, no advertised loader | Dataset integration contract if implemented |
| `agents/prompts/designer.md`, `agents/prompts/learner.md`, `rtlbaseline/cli.py` | Zero bytes, no active prompt/CLI loader; recorded in `research/results/dac/manifests/preregistration.json` and four `dac_exp_d/rehearsal/*/results/manifests/preregistration.json` files | Keep as inert fingerprint inputs; do not claim active | Versioned snapshot migration; prompt loader tests if activated |
| `baseline.v`, `reports/baseline_report.json` | Baseline compile/synthesis tests and historical source report | Preserve paths and bytes | Fixture migration would require provenance review |
| `.github/workflows/*.yml` | Reference, legacy candidate and generic candidate endpoints have distinct triggers, artifacts and callers; matrix and sequential D enforce different spend/reconciliation behavior | Keep all 12; no proven duplicate | Workflow-dispatch/artifact compatibility tests before consolidation |
| `research/*.py` and evidence subtrees | Protocol execution, mutation controls, synthetic vs real recovery, historic PPA and prospective reporting are distinct, with tests | Keep all; document specialized utilities | Separate scoped refactor with held-out receipt/replay tests |
| Existing design defaults in campaign/design_lab/trial code | Historical defaults and frozen cohorts have design-specific tables; generic manifest route also exists | Keep compatibility; no new design-specific logic | Generalize defaults separately with migration tests |
| Broader unused dependencies / commercial adapter skeletons | Lock authoritative; absence from default path does not establish no optional consumers | Do not prune lock or install datasets | Optional-import/backend matrix and reviewed dependency change |
| Skills / knowledge / RAG | Not deployed by the current code | PLANNED only | Versioned read-only retrieval into Designer/reflective advice; evaluator and scoring remain independent |

Frozen source references outweigh a superficial dead-code classification. No
file moves, adapter merges, workflow changes, scoring changes or tool-pin changes
were performed. New code commits would naturally have a new source identity;
do not rewrite historical snapshots to make resume accept changed source.

## Evidence guarantees

Preserve byte-for-byte all `benchmarks/`, `physical/`, `configs/`, `uv.lock`,
`pyproject.toml`, `reports/`, `research/`, runtime Python and workflow files.
This includes manifests, formal contracts, SDC, candidate fixtures, hashes,
ancestry, raw tool outputs and failed/inconclusive results. Candidate and baseline
paths are not moved. No existing experiment is resumed or regenerated.
The eight-family/fourteen-check taxonomy and 36-trial schedule remain unchanged:
four designs × three feedback arms × seeds 11/23/37; at most two attempts per
trial. Historical case studies and repeated recovery runs are not independent
prospective trials.

## Validation

Initial checks: 651 tests and 15 subtests passed; Ruff lint passed; Ruff format
reported 278 formatted files (includes local untracked Python). Ten active core
imports and five supported CLI help paths passed; all 12 workflow YAML files
parsed. No workflow was edited. Final results are recorded below after cleanup.

No model requests, remote physical jobs, pushes, licensed tools, installs or
network campaigns were authorized or launched. Local Icarus/Yosys tests are
actual tool executions; mocked backend tests do not establish routed PPA.

### Final results

| Check | Result |
|---|---|
| `uv run --no-sync python -m pytest -q` | PASS: 651 tests, 15 subtests, 25.67 seconds; no pytest skips/failures |
| `uv run --no-sync ruff check .` | PASS |
| `uv run --no-sync ruff format --check .` | PASS: 279 files already formatted (whole checkout, including local untracked Python) |
| Active core imports | PASS: run_campaign, evaluation_tools, evaluation_engine, learning_engine, designer, evaluator, learner, rtlbaseline.runner, design_lab, trial_executor |
| Supported CLI `--help` | PASS: rtlbaseline.runner, agents.run_campaign, research.design_lab, research.trial_executor, scripts.physical.automate_candidate |
| Fresh local baseline CLI | PASS: compilation, self-checking simulation, generic synthesis; 13 generic cells in this local run; no mapping or physical measurement |
| Campaign config-only quickstart | PASS: supplied fresh local baseline, no `--execute`; no model or EDA launched by validation |
| Workflow YAML | PASS: all 12 parsed with PyYAML; existing workflow-reference/compatibility regression tests included in pytest; no workflows edited |
| Module map / docs | PASS: 207 unique populated rows, existing paths or explicitly deleted/grouped paths, local links and mirrored Mermaid source |
| User changes / protected paths | PASS: original README appended notes remain byte-identical; initial untracked work retained; tracked diff limited to the five audited edit/delete paths |
| Actual formal proof | SKIPPED: EQY and SymbiYosys unavailable on PATH. Formal policy/status unit tests ran; they are not actual proof |
| Liberty mapping / routed physical / power / energy | SKIPPED: no matching resources selected, OpenROAD unavailable on PATH, no remote/licensed execution authorized; no improvement claim |
| GitHub Actions dispatch / actionlint | SKIPPED: no remote dispatch authorized; actionlint not installed. YAML parsing does not prove hosted execution |

Local quickstart evidence is under
`/tmp/rtlrecipe-cleanup-a049074/local-smoke-baseline/`, separate from all existing
reports; physical and energy status remained NOT_MEASURED and mapping NOT_RUN.
Temporary source/status snapshots are local audit aids, not new research results.
No new runtime tests were added because runtime interfaces were unchanged;
existing regression tests protect the exact deletion decisions. Documentation
validation checked links, CSV shape/path coverage and the README command paths.
No runtime Python source was changed solely to fix stale docstrings; the map
explicitly describes current behavior instead.

Final `git diff --name-status`:

```text
M AGENTS.md
M README.md
D agents/reflective_learner.py.bak
D requirements.txt
D skills/SKILLS.md
```

Five new documentation files are untracked until review/staging:
`docs/ARCHITECTURE.md`, `docs/ARCHITECTURE.mmd`, `docs/MODULE_MAP.csv`,
`docs/CLEANUP_AUDIT.md`, `docs/CLEANUP_TRACKED_TREE.txt`.
No frozen input, runtime source, toolchain pin, experiment evidence or scoring
rule appears in the diff. The staging index remains empty. HEAD remains
`a049074e674b322a82a27d306bbe3f1bf1f7865b`; no commits, pushes or PR merges made.

Proposed review commits (not created):
1. `docs: document RTLRecipe architecture and cleanup audit` — docs plus the
   supported README rewrite and RTL-specific operating agreement. Review the
   pre-existing README local-note additions separately before committing it.
2. `chore: remove obsolete dependency example and unused scaffolding` — only
   the three exact deletions above.

Remaining risks: broken dormant modules remain importable by external users
unless they follow the supported entry-point map; generic campaigns lack the
research trial monetary ceiling; future designs may hit existing multi-file or
physical backend constraints. These require separately reviewed runtime work,
not speculative cleanup. Any future source migration must preserve old source
snapshots and use a new scientific identity rather than editing old receipts.
