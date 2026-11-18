# RTLRecipe unified design experiment

This is a one-design exploratory entry point reusing the existing
agents.run_campaign, rtlbaseline.runner, pinned OSS CAD Suite and the
authoritative eight-family/fourteen-check protocol.

It is NOT DAC Experiment A or D. Do not pool generic test candidates with
preregistered A/D independent trial results.

## Submit design / spec / constraints

Commit files under benchmarks/ or submissions/. Example:

    submissions/my_block/design.toml
    submissions/my_block/my_block.v
    submissions/my_block/spec.md
    submissions/my_block/constraints.sdc
    submissions/my_block/my_block_tb.v

The corresponding design.toml:

    [design]
    id = "my_block"
    source = "UserSubmitted"
    source_kind = "open_source"
    top_module = "my_block"

    [files]
    rtl = ["my_block.v"]
    specification = "spec.md"
    testbenches = ["my_block_tb.v"]
    constraints = "constraints.sdc"

    [verification]
    testbench_top = "my_block_tb"
    success_marker = "RTLRECIPE_PASS"
    # For reviewed remote PPA only:
    # physical_pins = "configs/toolchains/my_block_orfs.toml"

Self-checking testbench must print the marker ONLY if all checks pass. New
designs require this validation oracle in addition to RTL/spec/constraints;
without an independent testbench or formal contract the system cannot claim
functional verification. Existing Counter12, MAC, ALU64 and FSM benchmarks have
recognized testbench tops and pass markers and can omit the verification table.
Complex multi-file RTL may need further backend work.

## Trigger the single workflow

After this feature has merged into main:

    gh workflow run rtlrecipe-design-experiment.yml \
      --repo belsguidetotech/RTLOpt --ref main \
      -f manifest=benchmarks/open_source/rtlopt/mac/design.toml

Default is no model spend: builds a real golden baseline and exports the
report with no generated candidate.

To run one genuine Designer/Evaluator/Learner attempt:

    gh workflow run rtlrecipe-design-experiment.yml \
      --repo belsguidetotech/RTLOpt --ref main \
      -f manifest=benchmarks/open_source/rtlopt/mac/design.toml \
      -F execute=true -f feedback_mode=local \
      -f learner_mode=deterministic -F max_iterations=1

Optional reflective GLM Learner: change learner_mode to reflective (extra
paid model calls). To automatically measure each locally verified candidate
through the paired routed PPA workflow and let the next Designer use physical
feedback, launch the same design workflow with explicit physical approval:

    gh workflow run rtlrecipe-design-experiment.yml \
      --repo belsguidetotech/RTLOpt --ref main \
      -f manifest=benchmarks/open_source/rtlopt/mac/design.toml \
      -F execute=true -f feedback_mode=physical \
      -f learner_mode=reflective -F max_iterations=2 \
      -F physical_approved=true

No pre-created physical branch or manual candidate ZIP staging is necessary.
The orchestrator creates a unique `physical/rtlrecipe-RUN_ID-ATTEMPT` branch
**only after** a candidate passes compilation, functional simulation, EQY formal
equivalence, and generic synthesis. It independently re-verifies candidate
bytes, publishes a hash-checked RTL commit, triggers a pinned physical workflow,
downloads the paired evidence, independently replays it, and attaches a new
physical Evaluator and deterministic Learner record before the next iteration.
Only the explicitly approved physical feedback arm exposes physical measurements
to the next Designer. Failed or repeated candidates never enter physical PPA.
If a suitable existing branch is intentionally approved, pass `physical_branch`
as before; this preserves the reviewed legacy behavior. A 2-iteration campaign
can invoke up to two separate paired PPA implementations; provider spending
limits and GitHub Actions compute authorization remain the operator's duty.

Observe and download:

    gh run list --repo belsguidetotech/RTLOpt \
      --workflow rtlrecipe-design-experiment.yml --limit 5

    gh run download RUN_ID --repo belsguidetotech/RTLOpt \
      --name rtlrecipe-design-RUN_ID-1 --dir /tmp/rtlrecipe-design

Store API credentials ONLY as GitHub Actions secrets RTLOPT_LLM_API_KEY and
RTLOPT_LEARNER_API_KEY, or fallback OPENROUTER_API_KEY. Never commit keys.

## Environment and limitations

Ubuntu 24.04, locked Python 3.14, pinned setup-uv action, SHA256-verified OSS
CAD Suite 2026-11-10 (Icarus, Yosys, EQY). Tool version and source hashes are
recorded in baseline/candidate evidence. Designer: Claude Sonnet 4.6 through
OpenRouter amazon-bedrock/global, no seed sent. Optional Learner: GLM 5.3
through wafer/us, requested seed 11.

The generic agent campaign does NOT enforce A/D's monetary cost ceiling.
Provider-side caps and separate authorization are required before live use.
The hosted design workflow opts into `configs/inference/design_lab_hosted.yaml`
for fail-closed timeout handling. Each stage has one configured output budget;
network read timeouts are **not automatically retried**, because provider-side
billing may be unknown after a client disconnect. Such a failure is recorded as
`INFERENCE_FAILED` in the campaign ledger and export, with a nonzero hosted
workflow status. Previously completed candidate evaluations, physical receipts
and Learner feedback remain in the uploaded artifact. A failed hosted run is
**not automatically resumed**: do not rerun the same workflow expecting it to
reuse earlier model calls or PPA jobs. Existing manually initiated local
campaigns keep their own recovery policy selection.
Candidate iteration ceiling is 1-5. For physical runs, ensure ORFS resources
and the existing physical branch have approval; a passing CI does not grant
permission to spend or publish. This hosted workflow is for open-source data.
Proprietary RTL and Cadence require a restricted licensed runner and extra
configuration; do not upload proprietary designs to public Actions.

## Evidence artifact per workflow run

- input.json: input hashes, benchmark identities, verification oracle and pins.
- baseline/baseline_report.json: actual golden compile/simulation/synthesis.
- campaign/<candidate>/proposal.json and RTL files: generated RTL and hypothesis.
- campaign/<candidate>/evaluations/: independent per-stage Evaluator reports.
- campaign/<candidate>/learning/: Learner feedback, evidence and next action.
- exports/checks.csv: all 14 protocol checks PER candidate, with clear PASS,
  FAIL, NOT_RUN or UNAVAILABLE labels.
- exports/report.md and report.json: candidate RTL pointers, evaluation table,
  physical progress and run IDs, paired routed metric deltas, and independently
  classified `IMPROVEMENT` / `NO_GAIN` / `TRADEOFF` where available.
  Formal verification alone is never classified as a PPA gain.
- exports/trajectory.mmd: editable Mermaid agent flow diagram.
- agent_exit.json: genuine model campaign subprocess outcome if executed.

No-spend runs show no candidate: they do NOT invent positive or zero success
results. Missing assertions/coverage, actual routed DRC, switching-based energy,
and full resource budget audit remain UNAVAILABLE unless independently
implemented and backed by receipts. Routed completion alone is not a DRC pass;
estimated power is not measured energy.

For DAC, use these outputs for qualitative demonstrations and quick onboarding,
while keeping the preregistered 36-trial D and 3-trial A studies separate.
