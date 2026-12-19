"""RTL compilation stage using Icarus Verilog."""

from pathlib import Path

from rtlbaseline.backends.base import (
    get_tool_version,
    run_tool,
    sha256_file,
)
from rtlbaseline.config import DesignConfig
from rtlbaseline.sv_bundle import elaborate


def compile_rtl(
    config: DesignConfig,
    *,
    log_dir: str | Path,
    timeout: float = 120,
    working_dir: str | Path | None = None,
) -> dict:
    """Compile and elaborate the reference RTL without simulation.

    Args:
        config: Validated benchmark design configuration.
        log_dir: Directory for compilation logs.
        timeout: Maximum execution duration in seconds.

    Returns:
        JSON-serializable compilation result.
    """
    if config.bundle is not None:
        return elaborate(config, log_dir, timeout)[1]

    working_dir = (
        Path(working_dir).resolve(strict=True)
        if working_dir is not None
        else config.manifest_path.parent
    )

    command = [
        "iverilog",
        "-g2012",
        "-Wall",
        "-s",
        config.top_module,
        "-t",
        "null",
        *[str(path) for path in config.rtl_files],
    ]

    execution = run_tool(
        command,
        cwd=working_dir,
        log_dir=log_dir,
        name="compilation",
        timeout=timeout,
    )

    return {
        "status": execution.status,
        "tool": "iverilog",
        "tool_version": get_tool_version(
            ["iverilog", "-V"],
            cwd=working_dir,
        ),
        "top_module": config.top_module,
        "rtl_files": [
            {
                "path": (
                    str(path.relative_to(working_dir))
                    if path.is_relative_to(working_dir)
                    else str(path)
                ),
                "sha256": sha256_file(path),
            }
            for path in config.rtl_files
        ],
        "execution": execution.to_dict(),
    }
