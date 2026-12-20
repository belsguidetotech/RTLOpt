# Recovery qualification: twelve blocked designs

This is a diagnostic track, not an admission to the frozen benchmark or an
optimization campaign. The original upstream files, source lock, testbench
success markers and physical settings are unchanged. The cohort is the
projected remainder of the 45-design target if the current qualified batches
all finish successfully; review the final batch receipts separately.

| Design | Historical blocker | Next qualification step |
| --- | --- | --- |
| div_16bit | Hosted formal timeout (50553535522) | Inspect EQY partition and solver logs; prove identity without weakening correctness. |
| secworks_aes | Hosted formal timeout (50556692980) | Examine hierarchical proof and resource limits. |
| secworks_sha256 | Hosted formal error (50556692994) | Find the exact failing EQY/elaboration step. |
| alu | Hosted formal error (50643255705) | Inspect undriven/unknown output and signed arithmetic contracts before any RTL repair. |
| multi_booth_8bit | Hosted physical mapping failure (50643344177) | Investigate unsupported dynamic asynchronous load cell; retain asynchronous semantics or review a new contract. |
| ring_counter | Native simulation failure | Inspect first failing vector, reset, and sampling order; distinguish RTL and oracle defects. |
| clkgenerator | Native simulation failure | Simulation-delay oscillator has no external clock input; full digital ASIC PPA requires a separately reviewed physical specification. |
| freq_divbyeven | Native simulation failure | Probe a testbench instance-name-only repair; separately review generated-clock constraints. |
| float_multi | Native generic synthesis failure | Diagnose mixed clock/reset and multiple-writer logic; validate floating-point contract before fixing. |
| radix2_div | Native simulation failure | Diagnose arithmetic and handshake against original vectors. |
| synchronizer | Native generic synthesis failure | Probe source-domain reset correction; validate CDC and physical timing contract separately. |
| secworks_uart | Native simulation failure | Inspect original vector count, failing transaction, and protocol/reset contract. |

## Run

Use a new worktree, not one running an existing experiment. Use the existing
Python environment and the pinned OSS CAD Suite installation (including the
configured root environment variable). No API key, model calls, Git push, or
GitHub Actions dispatch is performed by this diagnostic runner.

```bash
BASE="$HOME/Desktop/skillbuilder/0ml/computing"
PY="$BASE/RTLOpt-dataset-expansion/.venv/bin/python"
cd "$BASE/RTLOpt-framework-f11-f15"
git fetch origin research/recovery-12-20261220
git worktree add --detach "$BASE/RTLOpt-recovery-12" FETCH_HEAD
cd "$BASE/RTLOpt-recovery-12"
"$PY" -m unittest discover -s tests -p test_benchmark_recovery.py -v
"$PY" -m scripts.benchmark.recovery --plan
```

Run the seven native diagnostics, with optional two proposed variant checks:

```bash
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT="$BASE/RTLOpt-dataset-expansion/experiments/recovery-native-$STAMP"
"$PY" -m scripts.benchmark.recovery --group native --probe-proposals \
  --timeout 300 --out "$OUT"
```

Run the five hosted-identity *local verification* diagnostics separately:

```bash
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT="$BASE/RTLOpt-dataset-expansion/experiments/recovery-identity-$STAMP"
"$PY" -m scripts.benchmark.recovery --group identity \
  --timeout 300 --out "$OUT"
```

For a focused diagnosis, use `--design synchronizer` (group native)
or `--design secworks_sha256` (group identity) and a fresh output.
Each operation uses the existing pinned toolchain and native/identity verifier.
The time limit is per stage, not per cohort; don't run many expensive formal
jobs in parallel on the same machine. A local identity verifier cannot
reproduce a hosted ORFS mapping failure itself.

## Output and promotion

Each output directory contains the pinned toolchain snapshot, the recovery
plan and runtime revision, each design's review JSON, stage logs (including
original diagnostic evidence), and summary.json. A proposal has separate
original/changed SHA-256 digests, an isolated variant source, and an independent
check directory. A successful diagnostic is not physical qualification; the
runner always records admission false and physical NOT_MEASURED. On a
per-design diagnostic exception, review diagnostic_error. Historical status
is not rewritten.

The two proposals are not automatically approved reference changes:
* Synchronizer: change the source-domain reset condition from brstn to arstn,
  matching its sensitivity list and source specification. This changes
  behavior when the two resets differ and is a specification repair, not an
  equivalence-preserving optimization of the defective original.
* Frequency divider: rename the testbench instance from checker (a
  SystemVerilog keyword) to checker_inst without changing expectations or
  success/failure markers.

Before running optimization, review reproducible failures and any source or
oracle changes. Register approved repairs with distinct immutable versions,
independent oracle evidence, applicable formal correctness evidence, pinned
physical constraints, and a successful hosted identity PPA receipt.
Simulation-delay clocks may remain unsupported as full PPA designs.
Do not pool a repaired version into the original cohort without disclosing
the version and experimental comparability. The existing campaign runner can
be used only after qualification; no automatic admission bypass is provided.

The pure safeguard tests do not run Icarus, Yosys, EQY or OpenROAD. Run the EDA
checks in the pinned environment before treating proposals as viable.
