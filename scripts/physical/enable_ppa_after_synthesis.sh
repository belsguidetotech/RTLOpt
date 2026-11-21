#!/usr/bin/env bash
# Install the existing, gated RTLRecipe PPA sidecar as a Mac LaunchAgent.
# No changes to Academy's Designer/Learner, and no GitHub Actions dispatch.
set -euo pipefail

if [[ $# -ne 2 ]]; then
  printf 'Usage: %s SSH_HOST PINNED_ORFS_CHECKOUT\n' "$0" >&2
  exit 2
fi
if [[ "$(uname -s)" != "Darwin" ]]; then
  echo 'This helper must be run on the Mac that performs PPA.' >&2
  exit 2
fi
ssh_host="$1"
if [[ ! "$ssh_host" =~ ^[A-Za-z0-9_.@-]+$ ]]; then
  echo 'Unsafe SSH host name.' >&2
  exit 2
fi
orfs_checkout="$(cd "$2" && pwd -P)"
repo="$(git rev-parse --show-toplevel)"
cd "$repo"

template='configs/experiments/mac_ppa_launchd.args.example'
if [[ ! -f "$template" ]]; then
  echo 'Missing committed PPA automation argument template.' >&2
  exit 2
fi
if [[ ! -f scripts/physical/ppa_tool_registry.py ]]; then
  echo 'Missing local persistent PPA tool registry; install the registry patch first.' >&2
  exit 2
fi

python_executable="${PYTHON:-python3}"
# Validate recorded executable identities; never guess a tool path during a scheduled run.
"$python_executable" - <<'PYTOOL'
from scripts.physical.ppa_tool_registry import DEFAULT_RECORD, load_verified

load_verified(DEFAULT_RECORD)
PYTOOL
config_dir="$HOME/.config/rtlrecipe"
args_file="$config_dir/ppa-after-synthesis.args"
mkdir -p "$config_dir"
"$python_executable" - "$template" "$args_file" "$ssh_host" "$orfs_checkout" <<'PY'
from pathlib import Path
import os
import sys

source, destination, ssh_host, orfs_checkout = sys.argv[1:]
lines = Path(source).read_text(encoding="utf-8").splitlines()
lines = [
    line.replace("__MAC_HOME__", str(Path.home())).replace("__SSH_HOST__", ssh_host)
    for line in lines
]
try:
    position = lines.index("--orfs-checkout")
except ValueError as exc:
    raise SystemExit("Missing --orfs-checkout in template") from exc
if position + 1 >= len(lines):
    raise SystemExit("Missing ORFS value in template")
lines[position + 1] = orfs_checkout
if any("\n" in value or "\r" in value for value in lines):
    raise SystemExit("Invalid line in PPA arguments")
rendered = "\n".join(lines) + "\n"
target = Path(destination)
if target.exists():
    if target.is_symlink() or target.read_text(encoding="utf-8") != rendered:
        raise SystemExit("Existing PPA args differ; inspect before changing: " + str(target))
else:
    with target.open("x", encoding="utf-8") as stream:
        stream.write(rendered)
    os.chmod(target, 0o600)
PY

"$python_executable" -m scripts.physical.ppa_tool_registry install-launchd \
  --repo "$repo" \
  --args-file "$args_file" \
  --interval 120

plist="$HOME/Library/LaunchAgents/org.rtlrecipe.local-ppa-locked.plist"
launchctl bootstrap "gui/$(id -u)" "$plist"
echo 'Enabled: every 120 seconds, export only verified+synthesized candidates; sync and run pinned ORFS on Mac.'
echo 'PPA status: experiments/ppa-summary.csv'
