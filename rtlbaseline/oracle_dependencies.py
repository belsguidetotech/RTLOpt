"""Resolve explicitly declared, hash-pinned local testbench includes.

The single-file evaluator supports static quoted include paths relative to the
manifest. It never searches the candidate directory for oracle dependencies.
General RTL filelists, packages, macros and include roots are a separate task.
"""

import hashlib
import re
from pathlib import Path

_STATIC = re.compile(r'^\s*`include\s+"([^"\r\n]+)"\s*(?://[^\r\n]*)?$', re.M)
_INCLUDE = re.compile(r"`include\b")


def read_pinned_dependencies(base: Path, raw: dict) -> tuple[tuple[Path, str], ...]:
    if not isinstance(raw, dict):
        raise ValueError("testbench_dependencies must be a path-to-SHA256 TOML table")
    entries = []
    for name, expected in sorted(raw.items()):
        relative = Path(name)
        if (
            not isinstance(expected, str)
            or not re.fullmatch(r"[0-9a-f]{64}", expected)
            or relative.is_absolute()
            or ".." in relative.parts
            or str(relative) != name
        ):
            raise ValueError(f"Invalid oracle dependency declaration: {name}")
        path = base / relative
        if path.resolve(strict=True) != path or not path.is_file():
            raise ValueError(
                f"Oracle dependency must be an ordinary manifest-relative file: {name}"
            )
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Oracle dependency SHA-256 mismatch: {name}")
        entries.append((path, expected))
    return tuple(entries)


def expand_oracle(base: Path, oracle: Path, dependencies: tuple[tuple[Path, str], ...]) -> str:
    """Expand declared includes from frozen bytes, never from the candidate cwd."""
    contents = {}
    for path, expected in dependencies:
        if path.resolve(strict=True) != path or not path.is_relative_to(base):
            raise ValueError("Unsafe oracle dependency path")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Oracle dependency SHA-256 mismatch: {path.name}")
        contents[path.relative_to(base).as_posix()] = data.decode("utf-8")
    used = set()

    def expand(text, stack):
        def replace(match):
            name = match.group(1)
            if name not in contents or name in stack:
                raise ValueError(f"Undeclared or cyclic oracle include: {name}")
            used.add(name)
            return "\n" + expand(contents[name], (*stack, name)) + "\n"

        output = _STATIC.sub(replace, text)
        if _INCLUDE.search(output):
            raise ValueError("Oracle contains unsupported or unresolved include directive")
        return output

    result = expand(oracle.read_text(encoding="utf-8"), ())
    if used != set(contents):
        raise ValueError("Unused declared oracle dependency")
    return result
