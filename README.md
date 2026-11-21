# RTLRecipe / RTLOpt

Verification-guided RTL optimization in Python. A bounded Coordinator connects
an RTL Designer, an independent deterministic Evaluator and an evidence-based
Learner. Candidate generation is optional; missing proof or measurement remains
explicitly unavailable. This is a research system, not a guarantee of PPA gains.

## Setup

`pyproject.toml` and `uv.lock` are authoritative. Python >=3.12 is declared;
`.python-version` and CI pin Python 3.14. With uv and the required tools installed:

```bash
uv sync --locked --group dev
uv run --no-sync python -m pytest -q
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
```

Dependency installation requires approval in restricted environments. Existing
environments can run the checks with `--no-sync` without installing anything.
Icarus Verilog (`iverilog`, `vvp`) and Yosys/ABC support local compilation,
simulation and synthesis. EQY and its configured engines are needed for formal
equivalence. Physical execution additionally needs reviewed pinned ORFS/OpenROAD
resources and explicit publication/compute approval. Commercial adapters require
authorized licensed infrastructure. See [architecture](docs/ARCHITECTURE.md).

## Local quickstart: no model spend

Use a **new** output directory to preserve prior results. This example measures a
reference fixture with local tools, then validates a campaign configuration:

```bash
uv run --no-sync python -m rtlbaseline.runner \
  benchmarks/open_source/rtllm/counter_12/design.toml \
  --testbench-top counter_12_tb --success-marker 'Your Design Passed' \
  --output-dir /tmp/rtlrecipe-example-baseline-NEW

uv run --no-sync python -m agents.run_campaign \
  --manifest benchmarks/open_source/rtllm/counter_12/design.toml \
  --baseline-report /tmp/rtlrecipe-example-baseline-NEW/baseline_report.json \
  --testbench-top counter_12_tb --success-marker 'Your Design Passed' \
  --output-dir /tmp/rtlrecipe-example-campaign-NEW --max-iterations 1
```

The second command omits `--execute`: it validates configuration and performs no
inference or EDA. This example baseline is a new local measurement, not a
replacement for frozen research evidence. It is not candidate formal proof or
physical PPA. Other designs supply their own manifest, specification, oracle and
constraints; the pipeline does not require this benchmark.

## Entry points and execution modes

| Entry point (`uv run --no-sync python -m ...`) | Behavior |
|---|---|
| `rtlbaseline.runner --help` | Reference compilation/simulation/generic synthesis; optional Liberty mapping and physical artifact parsing |
| `agents.run_campaign --help` | Configuration validation by default; `--execute` launches bounded Academy agents and configured inference/EDA |
| `research.design_lab --help` | `prepare` runs local baseline; `report` exports 14 checks; `execute` enables a bounded model campaign |
| `research.trial_executor --help` | `--dry-run` freezes plan/blocker evidence without inference/EDA; `--execute` requires approved resources |
| `scripts.physical.automate_candidate --help` | Opt-in publication/remote physical execution and verified artifact replay; separate approval required |

`agents/run_designer.py` is the interactive Designer runner; it can load a model,
so it is not a no-spend smoke command. Designer configuration is read by
`agents/run_designer.py` from `agents/config.yaml`, inference policy files and
supported environment variables. Evaluator stages are governed by typed policy
and campaign flags, not every declarative block in that YAML. Actual prompts are
in Python (`designer.py`, `ppa_prompts.py`, `reflective_learner.py`); empty prompt
Markdown files are retained only for frozen source compatibility.

No-spend planning, local EDA, hosted/local-model generation and remote physical
execution are separate modes. `--execute` may invoke a paid hosted model;
reflective Learner adds model calls. Generic campaigns do not enforce the
scientific trial executor's monetary ceiling. Remote physical automation also
requires explicit push/compute flags, compatible pins and verified local gates.
Never put API keys or restricted RTL in reports or public workflows.

Simulation passing is not formal proof. Generic or mapped area is not routed
PPA. Physical improvement requires formal-gated, settings-matched measurements;
estimated power is not measured energy per operation. Outputs include isolated
candidate/proposal artifacts, evaluation logs/hashes, Learner records and campaign
ledgers; keep these together for replay.

## Repository map

- [Architecture and before/after trees](docs/ARCHITECTURE.md)
- [Module inputs, outputs, callers and tests](docs/MODULE_MAP.csv)
- [Cleanup audit, retained legacy code and risks](docs/CLEANUP_AUDIT.md)
- [Exploratory design onboarding](research/docs/design_lab.md)
- [Research Experiment D](research/docs/experiment_d.md) and
  [authoritative 8-family/14-check protocol](research/protocols/rtlrecipe_8families_14checks.yaml)
- Core runtime: `agents/`; shared EDA: `rtlbaseline/`; frozen inputs:
  `benchmarks/`, `configs/`, `physical/`; scientific runtime/evidence: `research/`.

Skills/knowledge-base/RAG integration is **PLANNED**, not implemented here.

## Existing local notes (preserved)

The following pre-existing working-copy additions are retained for their owner.
They are not the supported quickstart above; review them separately before
publishing, spending, or dispatching workflows.

# Change model for learner
export RTLOPT_LEARNER_MODEL="z-ai/glm-5.3"
export RTLOPT_LEARNER_BASE_URL="https://openrouter.ai/api/v1"
export RTLOPT_LEARNER_OPENROUTER_PROVIDER="wafer/us"
export RTLOPT_LEARNER_API_KEY="$RTLOPT_LLM_API_KEY"
export RTLOPT_LEARNER_SEED=11

# Change model for designer
export RTLOPT_DESIGNER_PROVIDER="openai_compatible"
export RTLOPT_LLM_MODEL="anthropic/claude-sonnet-4.6"
export RTLOPT_LLM_BASE_URL="https://openrouter.ai/api/v1"
export RTLOPT_OPENROUTER_PROVIDER="amazon-bedrock/global"

export RTLOPT_LLM_SEND_SEED=0

export RTLOPT_LLM_MAX_TOKENS=8192
export RTLOPT_LLM_HYPOTHESIS_MAX_TOKENS=2048
export RTLOPT_LLM_TIMEOUT=300


# run agents
Each agent has a runner. agents.run_campaign launches designer, evaluator and learner. --physical-auto option invokes ppa. create github actions workflow to run the system, e.g.
```bash
gh workflow run rtlrecipe-live-mac-agent.yml \
  --repo belsguidetotech/RTLOpt \
  --ref main \
  -f execute=true
```

observe the run
```bash
gh run list \
  --repo belsguidetotech/RTLOpt \
  --workflow rtlrecipe-live-mac-agent.yml \
  --limit 3
```

## designer


## evaluator


## learner



# ppa 

bash scripts/env/run_with_toolchain.sh scripts.physical.automate_candidate \
  --proposal experiments/research_mac_sonnet_llm_004/2c6c5b06ade8/proposal.json \
  --manifest benchmarks/open_source/rtlopt/mac/design.toml \
  --baseline-report reports/baselines/rtlopt/mac/reference-v1/baseline_report.json \
  --output-dir experiments/research_mac_sonnet_llm_004 \
  --physical-artifact-dir reports/physical_runs \
  --physical-pins configs/toolchains/rtlopt_mac_orfs.toml \
  --workflow rtlrecipe-candidate-ppa.yml \
  --github-repo belsguidetotech/RTLOpt \
  --branch physical/rtlopt-mac-sonnet-001 \
  --campaign-id mac-sonnet-llm-recovery-004 \
  --testbench-top rtlopt_mac_tb \
  --success-marker RTLRECIPE_MAC_PASS \
  --execute \
  --allow-git-push


# step 1: compilation, simulation, synthesis
gh workflow run rtlrecipe-design-experiment.yml \
  --repo belsguidetotech/RTLOpt \
  --ref main \
  -f manifest=benchmarks/open_source/rtlopt/mac/design.toml

# step 2: workflow
gh workflow run rtlrecipe-design-experiment.yml \
  --repo belsguidetotech/RTLOpt \
  --ref main \
  -f manifest=benchmarks/open_source/rtlopt/mac/design.toml \
  -F execute=true \
  -f feedback_mode=local \
  -f learner_mode=reflective \
  -F max_iterations=2


# run designer and evaluator
START=2 END=2 PAID=1 bash scripts/run_paper36.sh
Bellachicago_2025
Bellaamerica_2026
Belland941129

# run ppa
bash "$HOME/Downloads/score_run_ppa.sh" 44253013562
bash "$HOME/Downloads/score_run_ppa_multi.sh" 44256535261

START=8 END=8 PAID=1 bash scripts/run_paper36.sh
START=9 END=9 PAID=1 bash scripts/run_paper36.sh