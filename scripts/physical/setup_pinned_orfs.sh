#!/usr/bin/env bash
set -euo pipefail
# Usage: bash scripts/physical/setup_pinned_orfs.sh CONFIG_ORFS_TOML INSTALL_DIRECTORY
# Source commit is taken from the versioned per-design TOML, never latest.
if [[ $# -ne 2 ]]; then
  echo "Usage: $0 configs/toolchains/rtlopt_alu64_orfs.toml /path/to/OpenROAD-flow-scripts" >&2
  exit 2
fi
PINS="$1"
DEST="$2"
if [[ -e "$DEST" ]]; then
  echo "Destination already exists; refusing to overwrite: $DEST" >&2
  exit 1
fi
readarray -t SOURCE < <(python3 - "$PINS" <<'PY'
import sys,tomllib
from pathlib import Path
p=tomllib.loads(Path(sys.argv[1]).read_text())
print(p['source']['repository'])
print(p['source']['commit'])
PY
)
REPOSITORY="${SOURCE[0]}"
COMMIT="${SOURCE[1]}"
if [[ ! "$REPOSITORY" =~ ^https://github\.com/The-OpenROAD-Project/OpenROAD-flow-scripts\.git$ ]]; then
  echo "Unsupported ORFS origin: $REPOSITORY" >&2
  exit 1
fi
if [[ ! "$COMMIT" =~ ^[0-9a-f]{40}$ ]]; then
  echo "ORFS source must be pinned by 40-character commit" >&2
  exit 1
fi
mkdir -p "$(dirname "$DEST")"
git init "$DEST"
git -C "$DEST" remote add origin "$REPOSITORY"
git -C "$DEST" fetch --depth 1 origin "$COMMIT"
git -C "$DEST" checkout --detach "$COMMIT"
ACTUAL="$(git -C "$DEST" rev-parse HEAD)"
test "$ACTUAL" = "$COMMIT"
printf 'Pinned ORFS checkout: %s\n' "$ACTUAL"
printf 'Next: install a compatible toolchain and check its Liberty/platform inputs with --doctor.\n'
