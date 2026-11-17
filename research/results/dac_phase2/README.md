# DAC phase 2: evidence and execution gates

PR #17 (merge commit c606642) established the frozen offline checkpoint. All new observations and outputs must use new directories; do not overwrite the frozen PR #17 data.

## Experimental status

| Study | Executed data | Current status |
| --- | --- | --- |
| A — Counter12 three-arm comparison | 0 independent optimization trials out of 3 planned | Blocked by reviewed baseline, local EQY, model/provider cost admission and runner authorization |
| B — Stateful recovery | 66 synthetic callback observations: 11 faults x 2 strategies x 3 timing repeats | Synthetic evidence only, not real EDA recovery |
| C — Holistic verification | 8 local RTL cases including 6 injected faults | 5 detected by local weak checks, 1/6 false accepted by weak screening; 14-check complete suite unavailable |
| D — Generalization | 0/36 independent optimization trials | Counter12, MAC, ALU64 and FSM manifest readiness checked; live scoring absent |

Existing tables I–IV: research/results/dac/tables/. Existing vector figures 1–4: research/results/dac/figures/. Figure 2 and Figure 4 explicitly show unavailable live results.

Table V is generated with the new read-only adapter:

    uv run --active --no-sync python -m research.generalization_table \
      --schedule research/results/dac/manifests/generalization_schedule.json \
      --readiness research/results/dac/manifests/generalization_readiness.json \
      --output-dir research/results/dac_phase2/table5-run01

For an actual new generalization trial cohort, append --trial-results <NEW-generalization-results> after it completes. The adapter rejects trial identities outside the frozen 36-trial schedule, duplicate runs, and completed projections lacking authoritative ledgers.

Professional main-paper architecture: research/results/dac_phase2/diagrams/professional_system.mmd. Explanatory kitchen metaphor: research/results/dac_phase2/diagrams/kitchen_metaphor.mmd.

## GitHub offline evidence

The additional GitHub Actions DAC offline evidence workflow repeats **actual local Icarus/Yosys mutation tests** and synthetic recovery fault injection on an Ubuntu runner, then uploads separate, source-specific results as an artifact. Those observations are a host replicate, not independent optimization trials and not a claim of EDA recovery acceleration. It does not read inference keys, invoke paid models or trigger remote physical design.

## The live Counter12 A gate

Frozen configuration: configs/experiments/dac_counter12_pilot_v1.toml.

Equal per arm: seed 11, 2 candidate attempts, 2 paired physical scoring runs, 6 model calls, 48,000 allocated tokens; single_shot receives no feedback, local_feedback only verified pre-layout evidence, physical_feedback receives verified routed evidence.

Before any --execute: obtain a reviewed, golden-matched Counter12 baseline report and its SHA-256, local EQY/Yosys/Icarus, approved inference spending and provider pricing, remote runner capacity, explicitly authorized inference/physical/publication actions and an existing matching remote physical branch. The resource template is research/protocols/execution_resources.example.toml; do not commit secrets. The remote physical workflow provisioning EQY does not automatically satisfy the executor's local EQY preflight.

Execute in a NEW results directory only after the gates pass:

    uv run --active --no-sync python -m research.trial_executor \
      --plan configs/experiments/dac_counter12_pilot_v1.toml \
      --output-dir <NEW-live-results-dir> --execute \
      --resources <approved-resources.toml>

Only resume using the identical frozen source, plan, resources and result directory. Unreceipted physical dispatch must be reconciled manually, never replayed blindly.

## Scientific interpretation

Paper Table II is the primary claim test. Its outcomes remain unavailable until valid model-generated trials, formal proofs and paired post-route PPA exist. Power estimates cannot be substituted for activity-based energy. Timing repetitions and candidates must not inflate independent-trial n.
