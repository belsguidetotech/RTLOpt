# RTLRecipe — automatic local PPA workflow (v3 review patch)

## Scope and evidence guarantees

This is a **GitHub-Actions-free**, CPU-side workflow for measured paired baseline/candidate physical PPA. It does **not** alter the active cluster GPU experiment, rewrite source evidence, or claim full Academy promotion. The existing RTLRecipe `physical_evidence.py` still requires GitHub-specific provenance for Coordinator attachment. We must implement and test a separate *local-provenance replayer* before saying the full Designer → routed-PPA → Academy Learner loop is complete.

What this patch DOES automate, when run on an awake Mac with dependencies: SSH-triggered export of completed verified candidates from cluster, rsync transfer, hash-validated import into the Mac worktree, fresh compilation/simulation/EQY/synthesis before physical admission, Docker ORFS paired baseline/candidate runs, immutable local physical receipts, status CSV and polling for new candidates. No GitHub Actions, no GitHub push, no cluster OpenROAD/GPU required. On macOS, verify pinned Linux container compatibility (`uname -m`, `docker version`, platform support). Power is estimated using default activity; energy is not measured.

### Files added / updated

- `scripts/physical/auto_local_ppa.py` (updates the v2 prototype: imports as scan source, watch without one failure blocking all)
- `scripts/physical/ppa_exchange.py` (new: export/import immutable candidate and proof bytes)
- `scripts/physical/ppa_auto_pipeline.py` (new: polling controller, optional SSH/rsync, local ORFS, CSV)
- `scripts/physical/setup_pinned_orfs.sh` (from v2)
- `configs/experiments/open_source_smoke_local_ppa.json` (four design families, unchanged pin files)
- `tests/test_auto_local_ppa.py` and `tests/test_ppa_exchange_and_auto_pipeline.py`

The patch is intended to be **extracted into the PPA development worktree**, NOT the uncommitted GPU experiment checkout. It does not delete or replace the existing physical modules. Inspect `tar -tzf` first and back up files if you modified the v2 prototype.

## A. On the cluster — export verified candidates (no ORFS required)

After copying the patch tarball to the cluster:

```bash
cd ~/projects/rtlrecipe-ppa
tar -tzf ~/rtlrecipe_local_workflow_v3.tar.gz
tar -xzf ~/rtlrecipe_local_workflow_v3.tar.gz
~/projects/rtlrecipe-e2e/.venv/bin/python -m pytest -q \
  tests/test_auto_local_ppa.py tests/test_ppa_exchange_and_auto_pipeline.py

~/projects/rtlrecipe-e2e/.venv/bin/python -m scripts.physical.ppa_exchange export \
  --source-repo "$HOME/projects/rtlrecipe-e2e" \
  --results-root "$HOME/projects/rtlrecipe-e2e/experiments/open-source-smoke-001" \
  --config configs/experiments/open_source_smoke_local_ppa.json \
  --outbox "$HOME/projects/rtlrecipe-ppa/ppa_outbox"
```

`ppa_outbox/<design>/<candidate-id>-<hash>/` contains unmodified `candidate.v`, original `evaluation.json`, optional `proposal.json`, `manifest.json` and `zz_READY`. A safe sync can copy those directories without altering trial histories. Source proof reports contain cluster absolute paths; **do not text-replace them.** Imported proof is NOT by itself trusted as a Mac proof: the local runner reruns all correctness gates.

Run export again when the queued Gemma seeds finish; it is idempotent. `Counter12` may have no eligible candidate; treat that as a negative/control result, not a routed improvement.

## B. On the Mac — prerequisite check (no EDA executed)

Use your local RTLRecipe PPA worktree (must contain identical golden RTL, physical config and pins to the cluster). Extract the same patch there:

```bash
cd "$HOME/projects/rtlrecipe-ppa"       # adjust to actual Mac checkout
# tar -xzf ~/Downloads/rtlrecipe_local_workflow_v3.tar.gz
python3 -m pytest -q tests/test_auto_local_ppa.py tests/test_ppa_exchange_and_auto_pipeline.py
uname -m
docker version
command -v yosys eqy iverilog vvp
```

The pinned ORFS git checkout must be available locally, at commit `64939f3717ad7c694199ba04cb98924b98022868`, with the required SKY130HD platform. The Mac must have Docker running and OSS CAD correctness tools on `PATH`. **Do not attempt physical routing before toolchain preflight succeeds.** The pinned `openroad/orfs@sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347` is Linux-based; test compatibility/performance on Apple Silicon.

### Manual one-time transfer and dry-run

From the Mac terminal (replace the cluster SSH alias with your actual configured alias):

```bash
mkdir -p "$HOME/rtlrecipe-ppa-transfer"
rsync -az --delay-updates --partial \
  YOUR_CLUSTER_SSH_ALIAS:~/projects/rtlrecipe-ppa/ppa_outbox/ \
  "$HOME/rtlrecipe-ppa-transfer/"

cd "$HOME/projects/rtlrecipe-ppa"
python3 -m scripts.physical.ppa_auto_pipeline \
  --repo "$PWD" \
  --config configs/experiments/open_source_smoke_local_ppa.json \
  --inbox "$HOME/rtlrecipe-ppa-transfer" \
  --imported-root "$PWD/experiments/ppa-imports" \
  --output-root "$PWD/experiments/local-ppa-docker-001" \
  --summary-csv "$PWD/experiments/ppa-summary.csv"
```

Expect `VERIFIED_IMPORTED_CANDIDATES=<number>` and CSV status `PENDING` or `NO_VERIFIED_CANDIDATE`. It does not run EDA without `--execute`.

### One-shot measured PPA (requires Docker + correctness tools)

```bash
python3 -m scripts.physical.ppa_auto_pipeline \
  --repo "$PWD" \
  --config configs/experiments/open_source_smoke_local_ppa.json \
  --inbox "$HOME/rtlrecipe-ppa-transfer" \
  --imported-root "$PWD/experiments/ppa-imports" \
  --output-root "$PWD/experiments/local-ppa-docker-001" \
  --summary-csv "$PWD/experiments/ppa-summary.csv" \
  --orfs-checkout "$HOME/tools/OpenROAD-flow-scripts" \
  --backend docker --threads 4 --execute
```

For initial validation, run one ALU64 candidate first, inspect `experiments/local-ppa-docker-001/rtlopt-alu64/<id>/` then authorize all designs. The prototype currently processes all eligible candidates when `--execute` is used; narrow the imported inbox to the ALU64 package to limit an initial trial. Use a new `--output-root` if a failed ORFS attempt needs a clean rerun: the original failed work tree is deliberately not overwritten.

## C. Fully automatic SSH polling from the Mac

Use the following **one terminal command on the Mac** after verifying the dry-run and an actual Docker ORFS run. Replace `YOUR_CLUSTER_SSH_ALIAS` with a working SSH alias and `REMOTE_PYTHON` with the existing cluster virtual environment interpreter. `--watch-seconds 300` means check every five minutes. The runner itself performs the lightweight remote export over SSH, pulls completed bundles via rsync, validates/imports, triggers Docker routing and updates a CSV.

```bash
cd "$HOME/projects/rtlrecipe-ppa"
python3 -m scripts.physical.ppa_auto_pipeline \
  --repo "$PWD" \
  --config configs/experiments/open_source_smoke_local_ppa.json \
  --inbox "$HOME/rtlrecipe-ppa-transfer" \
  --imported-root "$PWD/experiments/ppa-imports" \
  --output-root "$PWD/experiments/local-ppa-docker-001" \
  --summary-csv "$PWD/experiments/ppa-summary.csv" \
  --orfs-checkout "$HOME/tools/OpenROAD-flow-scripts" \
  --backend docker --threads 4 --execute --watch-seconds 300 \
  --ssh-host YOUR_CLUSTER_SSH_ALIAS \
  --remote-runner /home/bellahe/projects/rtlrecipe-ppa \
  --remote-repo /home/bellahe/projects/rtlrecipe-e2e \
  --remote-plan configs/experiments/open_source_smoke_local_ppa.json \
  --remote-python /home/bellahe/projects/rtlrecipe-e2e/.venv/bin/python \
  --remote-outbox /home/bellahe/projects/rtlrecipe-ppa/ppa_outbox \
  --remote-results /home/bellahe/projects/rtlrecipe-e2e/experiments/open-source-smoke-001 \
  --remote-results /home/bellahe/projects/rtlrecipe-e2e/experiments/gemma4-extra-001
```

Automatic sync needs passwordless SSH (`BatchMode=yes`), a Mac that remains awake, and a running Docker daemon. It is a **foreground controller**; terminal closure stops polling unless you put it under macOS `launchd`. It uses `fcntl` locking to avoid two controllers concurrently processing the same output root. The cluster's OpenROAD extraction can continue/stop independently; cluster PPA tool installation is NOT needed for this Mac Docker workflow.

## D. Proof & measurement boundaries (research integrity)

Every original cluster report is preserved byte-for-byte. The package metadata checks hashes for both candidate and golden RTL. Local physical admission calls `scripts.physical.verify_candidate.verify_candidate` and requires passing compilation, simulation, EQY and generic synthesis. Physical measurement stages use the exact pinned ORFS revision, Liberty hash and baseline/candidate config; results are written to `local_ppa.json`, not a falsified GitHub Actions receipt. The comparison file records post-route area, timing and estimated power only if both physical designs have a passing endpoint.

**Critical limitation:** `local_ppa.json` says `promotion_eligible=false`. The current Academy `attach_completed_evaluation` and `agents/physical_evidence.py` still expect an independently replayed `EvaluationResult` with GitHub-specific provenance. Before claiming *full* Academy physical-learner closure, implement a local-provenance replay path, reuse EvaluationEngine and Coordinator attachment with the same immutable evidence contract, and add tamper/resume/feedback tests. Do not change `github_actions_run_id` to a fake value, do not infer routed PPA improvement from the old synthesis percentages, and do not promote a failing or missing measurement.

### Four-design evidence expectations

- `rtlopt-alu64`: verified candidate `fb7fb37052b2`, generic synthesis reduction previously observed; route for actual area/WNS/power.
- `rtlopt-fsm`: verified candidate `b7e24b89cd9c`; route for possible area/clock tradeoff.
- `rtlopt-mac`: verified candidate `99e3c1404fc2`; route to check whether carry-select affects timing positively.
- `rtllm-counter12`: if no formally verified candidate is eligible, report `NO_VERIFIED_CANDIDATE` rather than fabricated PPA. A separate baseline-only reference implementation measurement is a possible follow-up, not implemented in this patch.

## Safe review and testing

Run `python3 -m pytest -q tests/test_auto_local_ppa.py tests/test_ppa_exchange_and_auto_pipeline.py`. All mock tests use a temporary local design and fake evaluation files; they do not execute Docker or prove ORFS compatibility. Preserve the original branch and experiment evidence. Do not merge to main until one real pinned baseline/candidate pair produces valid results on the Mac and the Academy local-evidence replay contract is verified.

## E. Auto-start every five minutes using macOS launchd (optional)

The patch includes a safe LaunchAgent generator and an **argument-file template**. In your Mac PPA checkout:

```bash
mkdir -p "$HOME/.config/rtlrecipe"
cp configs/experiments/mac_ppa_launchd.args.example \
   "$HOME/.config/rtlrecipe/ppa.args"
# Edit ppa.args: replace __MAC_HOME__ with the actual absolute Mac home path
# and __SSH_HOST__ with your working SSH alias. One argument per line.
# Before enabling: run one check by hand (no loop):
python3 -m scripts.physical.ppa_auto_pipeline \
  @"$HOME/.config/rtlrecipe/ppa.args"

python3 -m scripts.physical.install_launchd_ppa \
  --repo "$PWD" \
  --args-file "$HOME/.config/rtlrecipe/ppa.args" \
  --interval 300

launchctl bootstrap "gui/$(id -u)" \
  "$HOME/Library/LaunchAgents/org.rtlrecipe.local-ppa.plist"
```

The generator refuses to overwrite an existing plist. To disable later, use:

```bash
launchctl bootout "gui/$(id -u)" \
  "$HOME/Library/LaunchAgents/org.rtlrecipe.local-ppa.plist"
```

The generated plist executes one complete sync/import/PPA pass every five minutes (not `--watch-seconds`); the controller takes a nonblocking file lock so overlapping runs will not duplicate routes. Its stdout/stderr are in `experiments/ppa-controller/`. `launchd` fires while the Mac is awake and the user is logged in; if Docker is stopped or SSH is unavailable, the check reports a blocker and can retry on a later interval. It does not run when the Mac is asleep. Don't enable until a **single manual `--execute` run** succeeds, or it may repeatedly encounter an incomplete ORFS work directory requiring inspection.
