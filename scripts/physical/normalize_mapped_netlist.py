"""Remove signed type qualifiers from fully technology-mapped gate-level declarations.

OpenSTA's structural netlist reader may reject 'input signed' even when the
Yosys-mapped netlist is functionally valid. This transform does not touch RTL
sources, only a final mapped Verilog netlist. It fails closed on behavioral
constructs or unexpected uses of the 'signed' token.
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
from pathlib import Path

SIGNED = re.compile(r"\bsigned\b")
DECL = re.compile(
    r"^(?P<left>[ \t]*(?:input|output|inout|wire)[ \t]+)"
    r"signed(?P<space>[ \t]+)"
    r"(?P<right>(?:\[[0-9]+:[0-9]+\][ \t]+)?[A-Za-z_\\][^;\s]*[ \t]*;[ \t]*)(?P<nl>\r?\n?)$"
)
BEHAVIORAL = re.compile(r"(?m)^[ \t]*(?:assign|always|initial|function|task)\b")


def normalize(path: Path) -> int:
    original = path.read_bytes()
    source = original.decode("utf-8")
    if BEHAVIORAL.search(source):
        raise ValueError("Refusing to normalize non-structural mapped netlist")
    fixed_lines: list[str] = []
    count = 0
    for number, line in enumerate(source.splitlines(keepends=True), start=1):
        if SIGNED.search(line):
            match = DECL.fullmatch(line)
            if not match:
                raise ValueError(f"Unexpected signed construct at line {number}: {line.strip()}")
            line = f"{match['left']}{match['right']}{match['nl']}"
            count += 1
        fixed_lines.append(line)
    normalized = "".join(fixed_lines).encode("utf-8")
    old_hash = hashlib.sha256(original).hexdigest()
    new_hash = hashlib.sha256(normalized).hexdigest()
    if count:
        temp = path.with_name(path.name + ".rtlrecipe-tmp")
        if temp.exists() or temp.is_symlink():
            raise FileExistsError(f"Temporary netlist path already exists: {temp}")
        try:
            with temp.open("xb") as handle:
                handle.write(normalized)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    print(
        f"RTLRecipe mapped-netlist signed declarations removed={count} "
        f"before_sha256={old_hash} after_sha256={new_hash}",
        flush=True,
    )
    return count


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: normalize_mapped_netlist.py /path/to/1_2_yosys.v")
    path = Path(sys.argv[1])
    if path.name != "1_2_yosys.v" or not path.is_file() or path.is_symlink():
        raise ValueError("Expected a regular Yosys 1_2_yosys.v netlist")
    normalize(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
