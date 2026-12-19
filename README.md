# RTLRecipe

One bounded, autonomous optimization campaign: LLM Designer, deterministic
Evaluator, gated hosted physical PPA, mandatory LLM Learner, and a local report.

## Run

Use the locked Python 3.14 environment and have `iverilog`, `vvp`, `yosys` and
`eqy` on PATH. Authenticate `gh` for the authorized GitHub repository. The
current design contract requires a standalone RTL file, an independent
self-checking testbench, a specification, and matching per-design ORFS pins.

Configure the Designer and Learner independently using environment variables:
`RTLOPT_LLM_MODEL`, `RTLOPT_LLM_BASE_URL`, `RTLOPT_LLM_API_KEY`,
`RTLOPT_LEARNER_MODEL`, `RTLOPT_LEARNER_BASE_URL`, `RTLOPT_LEARNER_API_KEY`.
Provider routing, token limits, timeouts, temperature and seed transmission are
also configurable. Never commit API keys. Use remote inference and publication
only for authorized inputs. Hosted physical execution currently requires an
`open_source` manifest.

Supply design-specific and experiment-specific inputs to the existing runner:

```sh
python -m agents.run_campaign run \
  --manifest "$MANIFEST" --physical-pins "$PINS" \
  --testbench-top "$TB_TOP" --success-marker "$SUCCESS_MARKER" \
  --toolchain-config configs/toolchains/oss_cad_suite.toml --auto-baseline \
  --campaign-id "$CAMPAIGN" --output-dir "experiments/$CAMPAIGN" \
  --max-iterations "$ITERATIONS" --seeds "$SEED" \
  --stop-policy fixed_budget --feedback-mode auto \
  --physical-github-repo "$GITHUB_REPO" --physical-branch "physical/$CAMPAIGN" \
  --physical-create-branch --physical-allow-git-push --allow-remote-model --execute
```

Use `python -m agents.run_campaign run --help` for the full interface. Use
`prepare` for baseline-only checks. Auto-baseline requires execution and a pinned
local toolchain configuration. Use a fresh campaign ID/output directory for a
new experiment or changed runtime, inputs, or settings. Resume only with the
original configuration and evidence bytes; an ambiguous prior dispatch requires
an exact matching `--physical-adopt-run-id`.

## Evaluation and evidence

Compilation, simulation, formal equivalence and generic synthesis determine
physical admission; the worker repeats these gates. Rejected, repeated and
no-gain attempts do not count as optimization successes. The LLM Learner receives
recorded evidence, including validated routed results when available. Accepted
reflection is mandatory, including on the final completed attempt. Inference or
integrity failures are recorded, not replaced by deterministic strategy advice.

The pinned ORFS SKY130HD worker emits structured results in the Actions log.
No GitHub artifact upload or download is required. The local campaign records
`result.json`, `ppa_report.md`, an append-only ledger, per-attempt evaluation
and inference receipts, and validated `ppa_results.json` where measured. Worker
results are not independent replay evidence and cannot authorize candidate
promotion. Estimated power uses default activity; energy is not measured.

See [runtime architecture](docs/ARCHITECTURE.md) and [historical evidence
index](docs/HISTORICAL_MANIFEST.json). Historical experiments retain their
original runtime revision, inputs, and evidence.

## Research log

See the [versioned research findings and experiment log](docs/research/README.md)
for observations, causes, analysis, solutions, evidence, diagrams, and planned
system improvements. The [initial research snapshot (v1)](docs/research/v1.md)
records the December 19, 2026 findings; subsequent versions preserve historical
results and link each new finding to its evidence.
