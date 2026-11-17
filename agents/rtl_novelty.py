"""Conservative detector for *cosmetic* RTL repetitions, not hardware equivalence.

Only numeric base notation, comments and redundant parentheses around a simple
indexed signal are normalized. This is NOT a formal, netlist, or PPA-equivalence
oracle. It can miss equivalent RTL; its purpose is to avoid obvious repeat runs.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

_CANDIDATE_ID = re.compile(r"[0-9a-f]{12}\Z")
_TOKEN = re.compile(
    r'"(?:\\.|[^"\\])*"|'
    r"\d+'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+|"
    r"[A-Za-z_$][A-Za-z0-9_$]*|"
    r"\d+|"
    r"\S"
)
_NUM = re.compile(r"(\d+)'([sS]?)([bBoOdDhH])([0-9a-fA-F_xXzZ?]+)\Z")
_BASE = {"b": 2, "o": 8, "d": 10, "h": 16}


def _remove_comment(match: re.Match[str]) -> str:
    value = match.group(0)
    # Preserve tool directives that could change synthesis, simulation or proof.
    if re.search(r"synopsys|synthesis|translate_|pragma|cadence|verilator", value, re.I):
        return value
    return " "


def cosmetic_fingerprint(rtl: str) -> str:
    """Hash an intentionally narrow normalized token stream."""
    # Preprocessor macros may depend on tokenization and spacing; do not
    # normalize them as if they were ordinary plain Verilog.
    if re.search(r"(?m)^\s*`", rtl):
        return hashlib.sha256(rtl.encode("utf-8")).hexdigest()
    source = re.sub(
        r'"(?:\\.|[^"\\])*"|/\*.*?\*/|//[^\n]*',
        lambda m: m.group(0) if m.group(0).startswith('"') else _remove_comment(m),
        rtl,
        flags=re.S,
    )
    tokens: list[str] = []
    for token in _TOKEN.findall(source):
        match = _NUM.fullmatch(token)
        if match:
            width, signed, base, digits = match.groups()
            digits = digits.replace("_", "")
            if not any(ch in digits.lower() for ch in ("x", "z", "?")):
                try:
                    value = int(digits, _BASE[base.lower()])
                    token = f"<NUM:{int(width)}:{bool(signed)}:{value}>"
                except ValueError:
                    pass
        tokens.append(token)
    simplified = []
    i = 0
    # Only `(signal[index])` --> `signal[index]` is normalized. No algebra,
    # operator precedence, state minimization, or semantic assumptions.
    while i < len(tokens):
        if (
            i + 5 < len(tokens)
            and tokens[i] == "("
            and re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", tokens[i + 1])
            and tokens[i + 2] == "["
            and re.fullmatch(r"\d+", tokens[i + 3])
            and tokens[i + 4] == "]"
            and tokens[i + 5] == ")"
        ):
            simplified.extend(tokens[i + 1 : i + 5])
            i += 6
        else:
            simplified.append(tokens[i])
            i += 1
    return hashlib.sha256(json.dumps(simplified, separators=(",", ":")).encode()).hexdigest()


def find_cosmetic_duplicate(
    candidate: str | Path, *, output_dir: str | Path, top_module: str
) -> str | None:
    """Find an earlier attempt in the same evidence root with the same token signature.

    Only valid, nonsymlink candidate folders in this frozen design's output root
    are considered. A match is a *likely cosmetic* repeat, never a proof.
    """
    supplied = Path(candidate)
    if supplied.is_symlink() or supplied.parent.is_symlink():
        raise ValueError("Candidate symlinks are forbidden")
    selected = supplied.resolve(strict=True)
    root = Path(output_dir).resolve(strict=True)
    if selected.parent.parent != root:
        raise ValueError("Candidate must be within its campaign output root")
    needle = cosmetic_fingerprint(selected.read_text(encoding="utf-8"))
    for previous in sorted(root.iterdir()):
        if not _CANDIDATE_ID.fullmatch(previous.name) or previous.is_symlink():
            continue
        if previous.resolve() == selected.parent:
            continue
        rtl = previous / "candidate.v"
        proposal = previous / "proposal.json"
        if rtl.is_symlink() or proposal.is_symlink() or not rtl.is_file() or not proposal.is_file():
            continue
        try:
            record = json.loads(proposal.read_text(encoding="utf-8"))
            if record.get("reference_module") != top_module:
                continue
            if cosmetic_fingerprint(rtl.read_text(encoding="utf-8")) == needle:
                return previous.name
        except (OSError, ValueError, UnicodeError):
            continue
    return None
