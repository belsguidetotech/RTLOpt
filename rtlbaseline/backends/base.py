"""Shared execution utilities for open-source and commercial EDA backends."""

import hashlib
import os
import re
import shlex
import signal
import subprocess
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


@dataclass(frozen=True)
class ToolResult:
    """Result of one external EDA tool execution."""

    status: str
    command: tuple[str, ...]
    returncode: int | None
    duration_seconds: float
    started_at_utc: str
    log_file: str
    error: str | None = None

    def to_dict(self) -> dict:
        """Return a JSON-serializable result."""
        return asdict(self)


def sha256_file(path: str | Path) -> str:
    """Calculate the SHA-256 hash of a design or configuration file."""

    digest = hashlib.sha256()

    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)

    return digest.hexdigest()


def get_tool_version(
    command: Sequence[str],
    *,
    cwd: str | Path,
    timeout: float = 15,
) -> str | None:
    """Return the first nonempty line of a tool's version output."""

    try:
        result = subprocess.run(
            list(command),
            cwd=Path(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None

    if result.returncode != 0:
        return None

    output = result.stdout + "\n" + result.stderr

    return next(
        (line.strip() for line in output.splitlines() if line.strip()),
        None,
    )


def run_tool(
    command: Sequence[str],
    *,
    cwd: str | Path,
    log_dir: str | Path,
    name: str,
    timeout: float = 120,
) -> ToolResult:
    """Execute an EDA tool without shell expansion and record its output."""

    if (
        isinstance(command, str)
        or not command
        or not all(isinstance(arg, str) and arg for arg in command)
    ):
        raise ValueError("Command must be a nonempty sequence of strings")

    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError("Invalid execution name")

    if timeout <= 0:
        raise ValueError("Timeout must be positive")

    args = tuple(command)
    working_dir = Path(cwd).resolve(strict=True)
    output_dir = Path(log_dir).resolve()

    output_dir.mkdir(parents=True, exist_ok=True)

    log_file = output_dir / f"{name}.log"
    started = datetime.now(timezone.utc).isoformat()
    start = time.perf_counter()

    status = "ERROR"
    returncode = None
    error = None

    with log_file.open("w", encoding="utf-8") as log:
        log.write(f"Started UTC: {started}\n")
        log.write(f"Working directory: {working_dir}\n")
        log.write(f"Command: {shlex.join(args)}\n")
        log.write("\n--- OUTPUT ---\n")
        log.flush()

        try:
            process = subprocess.Popen(
                args,
                cwd=working_dir,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=(os.name == "posix"),
            )

            try:
                returncode = process.wait(timeout=timeout)
                status = "PASS" if returncode == 0 else "FAIL"

            except subprocess.TimeoutExpired:
                status = "TIMEOUT"
                error = f"Command exceeded {timeout} seconds"

                if os.name == "posix":
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    process.kill()

                process.wait()

        except OSError as exc:
            status = "UNAVAILABLE" if isinstance(exc, FileNotFoundError) else "ERROR"
            error = f"{type(exc).__name__}: {exc}"

        duration = round(time.perf_counter() - start, 3)

        log.write("\n--- RESULT ---\n")
        log.write(f"Status: {status}\n")
        log.write(f"Return code: {returncode}\n")
        log.write(f"Duration seconds: {duration}\n")

        if error:
            log.write(f"Error: {error}\n")

    return ToolResult(
        status=status,
        command=args,
        returncode=returncode,
        duration_seconds=duration,
        started_at_utc=started,
        log_file=str(log_file),
        error=error,
    )
