"""Reproducible OSS CAD Suite preflight for a local RTL campaign.

This sets PATH in the current Python process (so rtlbaseline subprocesses inherit
it), verifies the pinned release and executables, and returns an evidence-ready
snapshot. It never downloads or installs tools and never edits the golden RTL.
"""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tomllib
from pathlib import Path

TOOLS: dict[str, tuple[str, ...]] = {
    "yosys": ("-V",),
    "eqy": ("--version",),
    "iverilog": ("-V",),
    "vvp": ("-V",),
    "sby": ("--version",),
    "z3": ("--version",),
}
VERSION_PREFIXES = {
    "yosys": "Yosys ",
    "eqy": "EQY ",
    "iverilog": "Icarus Verilog version ",
    "vvp": "Icarus Verilog runtime version ",
    "sby": "SBY ",
    "z3": "Z3 version ",
}
EXPECTED_TOOL_ROLES = {
    "compiler": "iverilog",
    "simulator": "vvp",
    "formal": "eqy",
    "synthesis": "yosys",
    "formal_driver": "sby",
    "smt_solver": "z3",
}


class ToolchainPreflightError(RuntimeError):
    """The requested EDA toolchain is unavailable or does not match its pin."""


def _first_line(output: str) -> str:
    return next((line.strip() for line in output.splitlines() if line.strip()), "")


def run_preflight(config_path: str | Path) -> dict[str, object]:
    """Validate one installed OSS CAD Suite and prepare this process's PATH."""

    config_file = Path(config_path).resolve(strict=True)
    with config_file.open("rb") as handle:
        config = tomllib.load(handle)
    settings = config.get("toolchain")
    versions = config.get("versions")
    legacy_versions = config.get("expected_versions")
    expected = versions if versions is not None else legacy_versions
    if not isinstance(settings, dict) or not isinstance(expected, dict):
        raise ToolchainPreflightError("Missing [toolchain] or [versions]")
    if versions is not None:
        missing = set(TOOLS) - set(versions)
        if missing:
            raise ToolchainPreflightError(f"Missing version pins: {', '.join(sorted(missing))}")
    if settings.get("name") != "oss_cad_suite":
        raise ToolchainPreflightError("Unsupported toolchain name")
    declared_tools = config.get("tools")
    if declared_tools is not None:
        if not isinstance(declared_tools, dict) or any(
            declared_tools.get(role) != tool for role, tool in EXPECTED_TOOL_ROLES.items()
        ):
            raise ToolchainPreflightError("[tools] must name the supported EDA executables")
    target_platform = settings.get("platform")
    actual_platform = f"{sys.platform}-{platform.machine().lower()}"
    if target_platform is not None and target_platform != actual_platform:
        raise ToolchainPreflightError(
            f"Platform mismatch: expected {target_platform}, got {actual_platform}"
        )

    env_name = settings.get("root_env")
    release = settings.get("release")
    if not isinstance(env_name, str) or not env_name or not isinstance(release, str):
        raise ToolchainPreflightError("Toolchain requires root_env and release strings")
    root_value = os.environ.get(env_name) or settings.get("default_root")
    if not isinstance(root_value, str) or not root_value.strip():
        raise ToolchainPreflightError(f"Set {env_name} or configure toolchain.default_root")
    root = Path(root_value).expanduser().resolve()
    bin_dir = root / "bin"
    version_file = root / "VERSION"
    if not bin_dir.is_dir() or not version_file.is_file():
        raise ToolchainPreflightError(f"Missing bin/ or VERSION in {root}")
    actual_release = version_file.read_text(encoding="utf-8").strip()
    if actual_release != release:
        raise ToolchainPreflightError(
            f"OSS CAD Suite release mismatch: expected {release}, got {actual_release}"
        )

    # rtlbaseline uses executable names, so subprocesses must inherit this PATH.
    original_path = os.environ.get("PATH", "")
    path_entries = original_path.split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join(
        [str(bin_dir), *(entry for entry in path_entries if entry != str(bin_dir))]
    )

    observed: dict[str, dict[str, str]] = {}
    for tool, args in TOOLS.items():
        executable = bin_dir / tool
        if not executable.is_file() or not os.access(executable, os.X_OK):
            raise ToolchainPreflightError(f"Missing executable: {executable}")
        try:
            process = subprocess.run(
                [str(executable), *args],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ToolchainPreflightError(f"Cannot invoke {tool}: {exc}") from exc
        output = _first_line(process.stdout) or _first_line(process.stderr)
        if process.returncode != 0 or not output:
            raise ToolchainPreflightError(f"{tool} version probe failed: {output}")
        prefix = expected.get(tool)
        if versions is not None and isinstance(prefix, str):
            prefix = VERSION_PREFIXES.get(tool, "") + prefix
        if prefix is not None and (not isinstance(prefix, str) or not output.startswith(prefix)):
            raise ToolchainPreflightError(
                f"{tool} version mismatch: expected prefix {prefix!r}, got {output!r}"
            )
        observed[tool] = {"path": str(executable), "version": output}

    return {
        "schema_version": "1.0",
        "toolchain": settings["name"],
        "backend": settings.get("backend"),
        "release": actual_release,
        "root": str(root),
        "platform": platform.platform(),
        "declared_tools": declared_tools,
        "verification_capabilities": config.get("verification"),
        "ppa_capabilities": config.get("ppa"),
        "config_path": str(config_file),
        "config_sha256": hashlib.sha256(config_file.read_bytes()).hexdigest(),
        "tools": observed,
    }


def save_snapshot(snapshot: dict[str, object], path: str | Path) -> Path:
    """Persist an immutable per-campaign toolchain fingerprint."""

    destination = Path(path).resolve()
    serialized = json.dumps(snapshot, indent=2, sort_keys=True) + "\n"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file():
        if destination.read_text(encoding="utf-8") != serialized:
            raise ToolchainPreflightError("Existing campaign uses a different toolchain")
        return destination
    try:
        with destination.open("x", encoding="utf-8") as handle:
            handle.write(serialized)
    except FileExistsError as exc:
        raise ToolchainPreflightError("Toolchain snapshot was created concurrently") from exc
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    print(json.dumps(run_preflight(args.config), indent=2, sort_keys=True))
