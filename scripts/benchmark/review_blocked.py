"""Prepare blocked native identities without changing formal or physical admission.

Runs the *existing* verification gate, preserves local logs, then diagnoses the
independently elaborated JSON if present. A structural match is advisory only:
it does not write an EQY PASS marker, alter a receipt, or qualify PPA.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

FORMAL = ("div_16bit", "secworks_aes", "secworks_sha256")
HELD = ("freq_div", "freq_divbyfrac", "freq_divbyodd", "square_wave")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical_netlist(value):
    """Remove only Yosys source-location metadata; keep all functional data.

    This intentionally does not canonicalize bit IDs or generated names. A false
    negative is preferable to guessing state correspondence.
    """
    if isinstance(value, list):
        return [canonical_netlist(v) for v in value]
    if isinstance(value, dict):
        output = {}
        for k, v in value.items():
            if k == "attributes" and isinstance(v, dict):
                output[k] = {
                    name: canonical_netlist(data) for name, data in v.items() if name != "src"
                }
            else:
                output[k] = canonical_netlist(v)
        return output
    return value


def compare_netlists(gold, gate, top):
    """Report exact structural match, with conservative exclusions (not proof)."""

    def inventory(netlist):
        modules = netlist.get("modules", {})
        if top not in modules or not modules[top].get("ports"):
            raise ValueError("Missing top or top ports")
        output_bits = sum(
            len(v["bits"])
            for v in modules[top]["ports"].values()
            if v["direction"] in {"output", "inout"}
        )
        if not output_bits:
            raise ValueError("Missing external outputs")
        for name, mod in modules.items():
            attrs = mod.get("attributes", {})
            if any(k in attrs for k in ("blackbox", "whitebox", "lib_whitebox")):
                raise ValueError(f"Opaque module: {name}")
            for cell in mod.get("cells", {}).values():
                kind = cell["type"]
                special = (
                    "$any",
                    "$all",
                    "$initstate",
                    "$equiv",
                    "$assert",
                    "$assume",
                    "$live",
                    "$fair",
                    "$cover",
                )
                if kind.startswith(special):
                    raise ValueError(f"Special formal cell: {kind}")
                if kind not in modules and not kind.startswith("$"):
                    raise ValueError(f"Unresolved cell: {kind}")
        normalized = canonical_netlist(netlist)
        encoded = json.dumps(normalized, sort_keys=True, separators=(",", ":")).encode()
        return digest(encoded), output_bits

    try:
        g, gb = inventory(gold)
        c, cb = inventory(gate)
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "INCONCLUSIVE", "reason": str(exc), "admission": False}
    return {
        "status": "STRUCTURAL_MATCH_ADVISORY" if g == c and gb == cb else "STRUCTURAL_DIFFERENCE",
        "gold_sha256": g,
        "gate_sha256": c,
        "gold_output_bits": gb,
        "gate_output_bits": cb,
        "admission": False,
        "reason": "Diagnostic only; production formal receipt still controls",
    }


def verify_identity_row(repo, row, output, timeout):
    from rtlbaseline.native_expansion import validate_row
    from scripts.physical.verify_candidate import verify_candidate

    validate_row(repo, row)
    if row["admission"] != "READY_IDENTITY_ATTEMPT":
        raise ValueError("Identity is not admitted for physical verification")
    if (repo / row["identity"]).read_bytes() != (repo / row["rtl"]).read_bytes():
        raise ValueError("Expected byte-identical editable RTL")
    receipt = verify_candidate(
        repo_root=repo,
        candidate=row["identity"],
        output_dir=output / "verification",
        testbench_top=row["testbench_top"],
        success_marker=row["success_marker"],
        manifest_path=row["manifest"],
        pins_file=row["pins"],
        timeout=timeout,
    )
    formal = receipt["raw_stages"].get("formal_equivalence", {})
    interfaces = formal.get("interface_validation") or {}
    execution = interfaces.get("execution") or {}
    comparison = {"status": "NOT_RUN", "admission": False}
    if (
        execution.get("status") == "PASS"
        and interfaces.get("golden") == interfaces.get("candidate")
    ):
        proof_input = Path(interfaces["script"]["path"]).parent
        gold, gate = proof_input / "gold.json", proof_input / "gate.json"
        if gold.is_file() and gate.is_file():
            comparison = compare_netlists(
                json.loads(gold.read_bytes()), json.loads(gate.read_bytes()), receipt["top_module"]
            )
    logs = []
    for label, item in (
        ("formal", formal),
        ("interface", interfaces),
        ("golden_elaboration", formal.get("golden_elaboration") or {}),
        ("candidate_elaboration", formal.get("candidate_elaboration") or {}),
    ):
        log = (item.get("execution") or {}).get("log_file")
        if log and Path(log).is_file():
            p = Path(log)
            logs.append(
                {
                    "stage": label,
                    "path": str(p),
                    "sha256": digest(p.read_bytes()),
                    "tail": p.read_text(errors="replace").splitlines()[-40:],
                }
            )
    return {
        "design": row["design"],
        "verification_status": receipt["status"],
        "stages": receipt["stages"],
        "formal_status": formal.get("status", "NOT_RUN"),
        "formal_reason": formal.get("reason"),
        "structural_diagnosis": comparison,
        "logs": logs,
        "physical_status": "NOT_MEASURED",
    }


def main():
    from rtlbaseline.native_expansion import read_expansion, validate_row

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--design", choices=FORMAL + HELD, action="append")
    p.add_argument("--timeout", type=float, default=300)
    args = p.parse_args()
    repo = args.repo.resolve(strict=True)
    out = args.out.resolve()
    if out.is_relative_to(repo / "benchmarks") or args.timeout <= 0:
        raise ValueError("Invalid diagnostic output or timeout")
    out.mkdir(parents=True, exist_ok=False)
    rows = {row["design"]: row for row in read_expansion(repo)["designs"]}
    reports = []
    for name in args.design or FORMAL + HELD:
        row = rows[name]
        validate_row(repo, row)
        if name in HELD:
            report = {
                "design": name,
                "status": row["admission"],
                "physical_review": row["physical_review"],
                "provenance": "LOCK_VALIDATED",
                "physical_status": "NOT_MEASURED",
                "next_action": "Review generated-clock/reset contract; see docs/BLOCKED_DESIGNS.md",
            }
        else:
            dest = out / name
            dest.mkdir()
            try:
                report = verify_identity_row(repo, row, dest, args.timeout)
            except (ValueError, KeyError, OSError, RuntimeError) as exc:
                report = {
                    "design": name,
                    "status": "ERROR",
                    "reason": str(exc),
                    "physical_status": "NOT_MEASURED",
                }
        reports.append(report)
        print(json.dumps(report, indent=2))
        with (out / f"{name}.json").open("x") as f:
            json.dump(report, f, indent=2, allow_nan=False)
    with (out / "summary.json").open("x") as f:
        json.dump(reports, f, indent=2, allow_nan=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
