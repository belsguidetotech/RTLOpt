# RTLRecipe

RTLRecipe runs a bounded Academy Designer–Evaluator–Learner loop for a standalone RTL design. The Designer generates candidate RTL, the Evaluator runs an independent oracle and EDA checks, and the Learner returns evidence-backed feedback. The Coordinator retains the best proved candidate under the chosen objective or records `NO_ELIGIBLE_IMPROVEMENT`.

## Run a design

Use the locked Python 3.14 environment and have `iverilog`, `vvp`, `yosys` and `eqy` on PATH. When EQY is unavailable, the trial still records compilation, simulation and available generic synthesis, with formal marked `UNAVAILABLE` and promotion blocked.

Put the golden RTL, independent self-checking testbench, specification and any constraints or workload in the design directory. Use one standalone RTL file and one testbench file. The oracle should exit nonzero on failure, have a bounded timeout, and emit its success marker only after all checks pass.

```toml
[design]
id = "my_design"
source = "local"
source_kind = "proprietary"  # open_source for public RTL
top_module = "my_dut"

[files]
rtl = ["golden.sv"]
testbenches = ["oracle.sv"]
specification = "spec.md"
constraints = "timing.sdc"  # optional for generic synthesis
```

Prepare a fresh reference baseline outside the design directory. For an existing research reference, use its authorized original evidence at its recorded revision. A newly measured baseline belongs to a new experiment.

```sh
uv run --no-sync python -m agents.run_campaign prepare \
  --manifest designs/my_design/design.toml --testbench-top oracle \
  --success-marker ORACLE_PASS --output-dir reports/my_design/reference
```

Configure a concrete OpenAI-compatible model and endpoint. For a server that accepts unauthenticated local requests, set `RTLOPT_LLM_API_KEY` to a local placeholder. A protected endpoint needs its actual key in that variable. Supply `--allow-remote-model` only when the endpoint is authorized to receive the design.

```sh
export RTLOPT_DESIGNER_PROVIDER=openai_compatible
export RTLOPT_LLM_MODEL=local-model-id
export RTLOPT_LLM_BASE_URL=http://localhost:8000/v1

uv run --no-sync python -m agents.run_campaign run \
  --manifest designs/my_design/design.toml \
  --baseline-report reports/my_design/reference/baseline_report.json \
  --testbench-top oracle --success-marker ORACLE_PASS \
  --output-dir experiments/my_design --campaign-id first \
  --seeds 11 23 37 --max-iterations 2 --execute
```

Omit `--execute` to validate settings and print the experiment declaration. Omit `--seeds` for one trial using the configured seed. Each seed uses a fresh Academy session, its own directory and the same frozen reference. New CLI trials default to `--stop-policy fixed_budget`: rejected, repeated, unchanged and no-gain proposals consume an attempt and allow another attempt while budget remains. Rejected or redundant proposals receive deterministic Academy Learner advice without independent EDA or PPA. Use `--stop-policy adaptive_budget` for legacy repeat/no-gain early stopping. Inference failures follow the configured inference recovery policy; integrity errors fail closed. The existing per-attempt repair limit and inference retry limits remain unchanged. Inference uses bounded requests and output tokens. An optional `RTLOPT_INFERENCE_POLICY` selects a versioned retry schedule from `configs/inference/` or another reviewed profile. An inference failure that terminates a trial gives a nonzero CLI exit after the other requested trials have run.

Repeat the same command and settings to recover an interrupted run. An already started attempt consumes its slot. Completed attempts are read from hash-checked evidence and the next attempt receives the saved lesson. A completed trial returns its existing result. A changed runtime, baseline, oracle, seed policy or toolchain requires a new output directory.

## Selection and evidence

Generic selection requires formal equivalence and passing compilation, simulation and generic synthesis. It minimizes Yosys generic cell count under matching synthesis settings. Add the same `--liberty PATH` to both commands for pre-layout mapped standard-cell area instead. Generic cell count and mapped area describe different endpoints from routed PPA.

For approved hosted physical PPA, pass `--physical-pins`, `--physical-github-repo`, `--physical-branch`, and `--physical-allow-git-push`. This path publishes only verified public RTL to the specified dedicated branch, checks repository and workflow parity, repeats formal gates on the worker, and independently replays matched ORFS results. `--physical-create-branch` authorizes creation of a dedicated `physical/` branch from the current revision. If dispatch was interrupted, pass `--physical-adopt-run-id` with the exact matching Actions run. Physical mode selects the Pareto frontier of measured, non-regressing routed improvements and uses no local metric as a substitute. The supported ORFS endpoint is the pinned SKY130HD flow. Default-activity power is an estimate. Energy per operation requires separate workload and activity evidence.

Each trial writes `experiment.json`, an append-only JSONL trajectory, `result.json`, and per-attempt RTL, proposal, inference receipts, evaluation, raw tool output, and Learner artifacts. Use `result.json` for the selection decision and its hash references. The [module and schema map](docs/ARCHITECTURE.md) describes the artifact contract. Historical sources and evidence are indexed by [immutable Git revision](docs/HISTORICAL_MANIFEST.json).
