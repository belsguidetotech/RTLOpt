#!/usr/bin/env bash
set -eo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

if [[ $# -eq 0 ]]; then
    echo "Usage: $0 PYTHON_MODULE [arguments...]" >&2
    exit 2
fi

# Keep the active Python virtual environment.
PYTHON="$(command -v python)"

# Use the default installation unless overridden.
export RTLOPT_OSS_CAD_ROOT="${RTLOPT_OSS_CAD_ROOT:-$HOME/opt/oss-cad-suite}"

# Load OSS CAD Suite for all subprocesses.
source "$RTLOPT_OSS_CAD_ROOT/environment"

# One automatic preflight per launched command.
"$PYTHON" -m agents.toolchain_preflight \
    "$REPO_ROOT/configs/toolchains/oss_cad_suite.toml" \
    >/dev/null

# Launch the actual pipeline.
exec "$PYTHON" -m "$@"
