"""Re-run a prior EQY configuration after excluding selected internal match points.

Diagnostic-only: does not mutate RTL, original EQY run, or onboarding evidence.
"""

import argparse
import fnmatch
import hashlib
import json
import os
import re
import signal
import subprocess
from pathlib import Path


class DiagnosticError(ValueError):
    """The diagnostic cannot be safely executed or interpreted."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def amend_eqy_config(original: str, excluded: list[str]) -> str:
    """Prepend exclusions before the default matcher and keep the original strategy."""
    if not excluded:
        raise DiagnosticError("Specify at least one internal signal to exclude")
    if not all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*\*?", name) for name in excluded):
        raise DiagnosticError("Exclude only internal names or prefix* patterns")
    if len(set(excluded)) != len(excluded):
        raise DiagnosticError("Duplicate exclusions")
    if re.search(r"^\[match(?:\s|\])", original, re.M):
        raise DiagnosticError("Existing match section: inspect/modify manually")
    sections = re.findall(r"^\[(.*?)\]$", original, re.M)
    if "gold" not in sections or "gate" not in sections:
        raise DiagnosticError("Source is not a complete EQY configuration")
    if not any(s.startswith("strategy ") for s in sections):
        raise DiagnosticError("Source EQY configuration has no strategy")
    start = "[match *]\n"
    for name in excluded:
        start += f"gold-nomatch {name}\ngate-nomatch {name}\n"
    # Explicit default matcher must run AFTER exclusions; EQY normally adds it.
    # Omitting nodefault preserves the standard remaining-net matches.
    return original.rstrip() + "\n\n" + start


def matched_nets(proof: Path) -> set[str]:
    matched = proof / "matched.ids"
    if not matched.is_file():
        raise DiagnosticError("Proof did not produce matched.ids")
    nets = set()
    for line in matched.read_text().splitlines():
        if line.startswith("#") or not line.strip():
            continue
        parts = line.split()
        if len(parts) != 3:
            raise DiagnosticError(f"Malformed matched.ids row: {line}")
        nets.update(parts[1:])
    return nets


def execute_eqy(config: Path, proof: Path, output: Path, timeout: int) -> int:
    """Run EQY in its own process group; reap descendants on timeout."""
    with (output / "eqy.stdout.txt").open("w") as log:
        proc = subprocess.Popen(  # noqa: S603 - argv is fixed and no shell is involved
            ["eqy", "-d", str(proof), str(config)],
            cwd=output,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            return proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--onboarding", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--exclude-internal", action="append", required=True)
    parser.add_argument("--observable", required=True, help="Expected final top-level output")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", args.observable):
        raise DiagnosticError("Observable must be a simple Verilog output name")
    if any(fnmatch.fnmatchcase(args.observable, p) for p in args.exclude_internal):
        raise DiagnosticError("Cannot exclude observable output from matching")
    onboarding_path = args.onboarding.resolve(strict=True)
    onboarding = json.loads(onboarding_path.read_text())
    prior = onboarding.get("formal", {})
    old_proof_str = prior.get("eqy_output_directory")
    if not old_proof_str:
        raise DiagnosticError("No original EQY output path in onboarding.json")
    old_proof = Path(old_proof_str).resolve(strict=True)
    previous_config = old_proof.parent / "comparison.eqy"
    if not previous_config.is_file():
        raise DiagnosticError(f"Missing prior EQY configuration: {previous_config}")

    output = args.output_dir.resolve()
    if output.exists():
        raise DiagnosticError(f"Output exists, refusing overwrite: {output}")
    if args.timeout <= 0:
        raise DiagnosticError("Timeout must be positive")
    changed = amend_eqy_config(previous_config.read_text(), args.exclude_internal)
    output.mkdir(parents=True, exist_ok=False)
    config = output / "comparison.eqy"
    config.write_text(changed)
    proof = output / "proof"
    record = {
        "status": "CONFIG_PREPARED_ONLY",
        "original_onboarding": str(onboarding_path),
        "original_onboarding_sha256": sha256(onboarding_path),
        "prior_proof": str(old_proof),
        "prior_config_sha256": sha256(previous_config),
        "config": str(config),
        "config_sha256": sha256(config),
        "excluded": args.exclude_internal,
        "observable": args.observable,
        "proof_dir": str(proof),
    }
    exit_code = 0
    if args.execute:
        try:
            return_code = execute_eqy(config, proof, output, args.timeout)
            record["eqy_exit_code"] = return_code
            record["status"] = "NOT_PROVEN"
            if (proof / "matched.ids").is_file():
                nets = matched_nets(proof)
                record["excluded_removed"] = all(
                    not any(fnmatch.fnmatchcase(net, pat) for net in nets)
                    for pat in args.exclude_internal
                )
                record["observable_matched"] = args.observable in nets
                if (
                    return_code == 0
                    and (proof / "PASS").is_file()
                    and not (proof / "FAIL").exists()
                    and record["excluded_removed"]
                    and record["observable_matched"]
                ):
                    record["status"] = "DIAGNOSTIC_PROVED"
                else:
                    record["status"] = "NOT_PROVEN_OR_INVALID_MATCH"
            exit_code = 0 if record["status"] == "DIAGNOSTIC_PROVED" else 2
        except subprocess.TimeoutExpired:
            record["status"] = "TIMEOUT"
            exit_code = 3
        except FileNotFoundError:
            record["status"] = "EQY_UNAVAILABLE"
            exit_code = 4
    (output / "diagnostic.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    print(
        json.dumps({k: record[k] for k in ("status", "proof_dir", "config_sha256")}, sort_keys=True)
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
