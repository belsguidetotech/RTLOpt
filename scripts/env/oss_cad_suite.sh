#!/usr/bin/env bash
# Source this file from an interactive bash/zsh shell; it does not change ~/.zshrc.
# Set RTLOPT_OSS_CAD_ROOT to the directory containing bin/ and VERSION first.

if [[ -z "${RTLOPT_OSS_CAD_ROOT:-}" ]]; then
    printf 'Set RTLOPT_OSS_CAD_ROOT before sourcing this file.\n' >&2
    return 1
fi

if [[ ! -d "${RTLOPT_OSS_CAD_ROOT}/bin" || ! -f "${RTLOPT_OSS_CAD_ROOT}/VERSION" ]]; then
    printf 'Not an OSS CAD Suite installation: %s\n' "$RTLOPT_OSS_CAD_ROOT" >&2
    return 1
fi

export PATH="${RTLOPT_OSS_CAD_ROOT}/bin:${PATH}"
printf 'OSS CAD Suite release: %s\n' "$(sed -n '1p' "${RTLOPT_OSS_CAD_ROOT}/VERSION")"
for executable in yosys eqy iverilog vvp; do
    if [[ ! -x "${RTLOPT_OSS_CAD_ROOT}/bin/${executable}" ]]; then
        printf 'Missing OSS CAD Suite executable: %s\n' "$executable" >&2
        return 1
    fi
    command -v "$executable" || return 1
done