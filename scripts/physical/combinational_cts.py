"""Apply an auditable, narrowly scoped CTS compatibility guard to pinned ORFS.

For a virtual-clock-only circuit there are no clock sinks; all other ORFS
placement/routing stages remain untouched. This guard is only installed when
[physical].profile == "combinational_io". It is NOT a timing bypass: setup,
DRV, DRC, antenna and implementation equivalence are still checked downstream.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tomllib
from pathlib import Path

from rtlbaseline.backends.physical_profiles import COMBINATIONAL_IO, get_profile

PINNED_CTS_BLOB_SHA = "e90c6f0698c78030a020c2f82600a95c230b4eaa"
ORIGINAL = "log_cmd clock_tree_synthesis {*}$cts_args"
REPLACEMENT = """if {[llength [all_registers]] == 0} {
  puts "RTLRecipe combinational_io: no register clock sinks; skip CTS only"
} else {
  log_cmd clock_tree_synthesis {*}$cts_args
}"""


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def git_blob_sha(content: bytes) -> str:
    header = b"blob " + str(len(content)).encode("ascii") + b"\0"
    return hashlib.sha1(header + content).hexdigest()


def install(*, pins: Path, flow: Path, evidence: Path) -> dict:
    with pins.open("rb") as stream:
        config = tomllib.load(stream)
    profile = get_profile(config)
    stage = flow / "scripts" / "cts.tcl"
    if not stage.is_file() or stage.is_symlink():
        raise ValueError("Missing trusted ORFS CTS stage script")
    original = stage.read_bytes()
    original_hash = sha(original)
    if profile == COMBINATIONAL_IO:
        if git_blob_sha(original) != PINNED_CTS_BLOB_SHA:
            raise ValueError("Pinned ORFS CTS source differs from reviewed Git blob")
        text = original.decode("utf-8")
        if text.count(ORIGINAL) != 1 or REPLACEMENT in text:
            raise ValueError("Pinned ORFS CTS script does not match expected structure")
        if "source $::env(SCRIPTS_DIR)/load.tcl" not in text:
            raise ValueError("Unknown ORFS CTS stage script")
        patched = text.replace(ORIGINAL, REPLACEMENT).encode("utf-8")
        stage.write_bytes(patched)
    else:
        patched = original
    record = {
        "schema_version": "1.0",
        "profile": profile,
        "stage": "scripts/cts.tcl",
        "original_sha256": original_hash,
        "result_sha256": sha(patched),
        "adapter_sha256": sha(Path(__file__).read_bytes()),
    }
    evidence.parent.mkdir(parents=True, exist_ok=True)
    with evidence.open("x", encoding="utf-8") as output:
        json.dump(record, output, indent=2, sort_keys=True)
        output.write("\n")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pins", required=True, type=Path)
    parser.add_argument("--flow", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(install(pins=args.pins, flow=args.flow, evidence=args.evidence)))


if __name__ == "__main__":
    main()
