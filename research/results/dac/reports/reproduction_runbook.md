# Experiment reproduction runbook

Use the locked RTLOpt environment and unchanged benchmark/physical inputs. No
command below installs dependencies or reads/displays credentials. The `--active
--no-sync` flags select the pre-existing environment on this development host.

```bash
uv run --active --no-sync ruff check .
uv run --active --no-sync ruff format --check .
uv run --active --no-sync python -m pytest -v
uv run --active --no-sync python -m research.trial_executor \
  --plan configs/experiments/dac_counter12_pilot_v1.toml \
  --output-dir research/results/dac --dry-run --resume
```

Dry-run preregisters/validates the frozen plan and resource ceiling without
inference or EDA dispatch. Its blocked trial records are not optimization results.

The operator authorized offline work only in this run. The following live-execution
commands are future instructions and are **not currently authorized**.
Before `--execute`, resolve the reported baseline/toolchain readiness and obtain
explicit spending/runner approval for the displayed maximum. Supply approved
resources through the executor's `--resources` interface, inspect its `--help`
for flags. The resource schema is documented by
`research/protocols/execution_resources.example.toml` (all authorizations default
false; never place credential values there). Then execute or resume the same
immutable plan:

```bash
uv run --active --no-sync python -m research.trial_executor \
  --plan configs/experiments/dac_counter12_pilot_v1.toml \
  --output-dir <new-live-results-directory> --execute --resources <approved-resources.toml>
uv run --active --no-sync python -m research.trial_executor \
  --plan configs/experiments/dac_counter12_pilot_v1.toml \
  --output-dir <same-live-results-directory> --execute --resume \
  --resources <approved-resources.toml>
```

Run the authorized offline fault injection and local RTL mutation experiments in a
fresh directory to preserve existing immutable observations:

```bash
uv run --active --no-sync python -m research.recovery_experiment   --output <fresh-results>/raw/recovery/recovery.json --repetitions 3
uv run --active --no-sync python -m research.verification_experiment   --repo . --output <fresh-results>/raw/verification --execute
```

The verification command executes local Icarus/Yosys gates only; it does not
launch remote scoring. Its missing formal/physical tools remain unavailable.
Keep raw run directories outside Git; commit only source-bound lightweight records
and raw evidence references. Never edit a frozen plan to accommodate an outcome.

Regenerate the descriptive tables/figures with:

```bash
uv run --active --no-sync python -m research.dac_report \
  --repo . --results research/results/dac \
  --schedule research/results/dac/manifests/pilot_schedule.json
```

Ghostscript (`gs`) is required for vector PDF export; SVG output remains vector.
No plotting-library dependency is added. Inspect all four figures and ensure
unavailable panels are not presented as measured optimization outcomes. The
report generator overwrites derived files only; authoritative raw evidence,
trial records and plans remain its read-only inputs. `report_inputs.json` lists
exact source checksums. Do not combine old pilot attempts into new-trial cohorts.
