"""Read only hash-bound tool diagnostics from the current candidate root."""

import hashlib
from pathlib import Path


def trace_excerpt(ref, candidate_root: Path, *, max_chars: int = 4096) -> dict | None:
    if ref is None:
        return None
    if not 256 <= max_chars <= 65536:
        raise ValueError("Invalid formal diagnostic context budget")
    path = Path(ref.path)
    root = candidate_root.resolve()
    if (
        path.is_symlink()
        or not path.is_file()
        or path.resolve() != path.absolute()
        or not path.resolve().is_relative_to(root)
    ):
        raise ValueError("Formal diagnostic escapes its candidate or contains a symlink")
    digest = hashlib.sha256()
    first = b""
    last = b""
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(65536), b""):
            digest.update(block)
            size += len(block)
            first = (first + block)[: max_chars // 2]
            last = (last + block)[-max_chars // 2 :]
    if digest.hexdigest() != ref.sha256:
        raise ValueError("Formal diagnostic bytes changed")
    return {
        "kind": "TOOL_TRACE_UNREPLAYED",
        "sha256": ref.sha256,
        "relative_path": str(path.resolve().relative_to(root)),
        "byte_count": size,
        "prefix": first.decode("utf-8", errors="replace"),
        "suffix": last.decode("utf-8", errors="replace"),
    }
