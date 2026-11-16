"""Pin and probe one RTL-OPT pair without changing the upstream dataset.

This stage checks inventory hashes, normalizes *only* the expert top-module
identifier in a derived copy, and optionally runs independent Icarus/EQY gates.
It intentionally cannot declare physical readiness: every new design needs its
own validated physical constraints, Liberty, testbench, and ORFS adapter.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

from research.diagnose_eqy_partition import (
    DiagnosticError,
    amend_eqy_config,
    execute_eqy,
    matched_nets,
)
from rtlbaseline.config import DesignConfig
from rtlbaseline.stages.compile import compile_rtl
from rtlbaseline.stages.equivalence import check_equivalence

MODULE = re.compile(r"(?m)^\s*module\s+([A-Za-z_][A-Za-z0-9_$]*)\b")
DESIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SHA = re.compile(r"^[0-9a-f]{40}$")


class OnboardingError(ValueError):
    """Dataset or formal evidence is unsuitable for a new research benchmark."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            text=True,
            check=True,
            capture_output=True,
            timeout=20,
        ).stdout.strip()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
        raise OnboardingError("Cannot verify pinned RTL-OPT Git revision") from exc


def checked_file(root: Path, value: str, expected: str) -> Path:
    rel = Path(value)
    if rel.is_absolute() or ".." in rel.parts:
        raise OnboardingError("Unsafe inventory file path")
    f = root / rel
    if f.is_symlink() or not f.is_file() or not f.resolve().is_relative_to(root):
        raise OnboardingError("Missing, symlinked, or external inventory file")
    if sha256(f) != expected:
        raise OnboardingError(f"Dataset input hash mismatch: {value}")
    return f


def single_module(text: str, label: str) -> tuple[str, re.Match[str]]:
    # This restriction avoids quietly renaming a module in a hierarchical design.
    matches = list(MODULE.finditer(text))
    if len(matches) != 1 or len(re.findall(r"\bendmodule\b", text)) != 1:
        raise OnboardingError(f"{label}: only single-module RTL supported in initial probe")
    return matches[0].group(1), matches[0]


def _observable_ports(source: str) -> set[str]:
    """Fail-closed ANSI-Verilog output extractor for this single-module pilot.

    Do not treat an incomplete list of 'observables' as a complete proof oracle.
    Wider/legacy HDL syntax must be supported by a dedicated reviewed adapter.
    """
    clean = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)
    match = re.search(
        r"\bmodule\s+[A-Za-z_][A-Za-z0-9_$]*\s*"
        r"(?:#\s*\([^()]*\)\s*)?\((.*?)\)\s*;",
        clean,
        re.S,
    )
    if match is None:
        raise OnboardingError("Cannot enumerate complete ANSI port declarations")
    ports = match.group(1)
    declarations = re.split(r",\s*(?=(?:input|output|inout)\b)", ports)
    outputs: set[str] = set()
    for decl in declarations:
        if not re.match(r"\s*output\b", decl):
            continue
        body = re.sub(r"^\s*output\b", "", decl)
        body = re.sub(r"\[[^\[\]]+\]", " ", body)
        body = re.sub(r"\b(wire|reg|logic|signed|unsigned|tri|integer)\b", " ", body)
        for name in body.split(","):
            name = name.strip()
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", name):
                raise OnboardingError("Unrecognized output port declaration")
            outputs.add(name)
    if not outputs:
        raise OnboardingError("Formal match policy requires enumerated output ports")
    return outputs


def _load_match_policy(path: Path, design: str, revision: str) -> dict[str, Any]:
    """Load an explicit, pinned policy; never guess exclusions from a failing proof."""
    policy = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(policy, dict):
        raise OnboardingError("Formal match policy must be a JSON object")
    if (
        policy.get("schema_version") != "1.0"
        or policy.get("dataset") != "RTL-OPT"
        or policy.get("design") != design
        or policy.get("upstream_git_revision") != revision
    ):
        raise OnboardingError("Match policy does not match frozen design and revision")
    exclusions = policy.get("exclude_internal")
    observables = policy.get("observable_outputs")
    if (
        not isinstance(exclusions, list)
        or not exclusions
        or not isinstance(observables, list)
        or not observables
        or len(set(exclusions)) != len(exclusions)
        or len(set(observables)) != len(observables)
    ):
        raise OnboardingError("Match policy requires distinct exclusions and outputs")
    if not all(
        isinstance(name, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*\*?", name)
        for name in exclusions
    ) or not all(
        isinstance(name, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", name)
        for name in observables
    ):
        raise OnboardingError("Unsafe match policy patterns")
    if any(fnmatch.fnmatchcase(out, pat) for out in observables for pat in exclusions):
        raise OnboardingError("Formal policy cannot exclude an observable output")
    return policy


def _retry_with_match_policy(
    *,
    formal: dict[str, Any],
    output: Path,
    policy: dict[str, Any],
    timeout: float,
) -> dict[str, Any]:
    """Reprove all matched observable outputs in a separate, hash-bound EQY run."""
    prior_proof = formal.get("eqy_output_directory")
    if not isinstance(prior_proof, str):
        raise OnboardingError("Prior EQY proof directory is missing")
    prior_config = Path(prior_proof).resolve(strict=True).parent / "comparison.eqy"
    if not prior_config.is_file():
        raise OnboardingError("Original EQY configuration is missing")
    staged = output / "formal_match_policy"
    staged.mkdir(parents=True, exist_ok=False)
    config = staged / "comparison.eqy"
    config.write_text(
        amend_eqy_config(prior_config.read_text(encoding="utf-8"), policy["exclude_internal"]),
        encoding="utf-8",
    )
    proof = staged / "proof"
    record: dict[str, Any] = {
        "status": "NOT_PROVEN",
        "policy_version": "1.0",
        "original_config_sha256": sha256(prior_config),
        "config_sha256": sha256(config),
        "exclusions": policy["exclude_internal"],
        "observable_outputs": policy["observable_outputs"],
        "proof_dir": str(proof),
    }
    try:
        code = execute_eqy(config, proof, staged, max(1, int(timeout)))
        record["eqy_exit_code"] = code
        if (proof / "matched.ids").is_file():
            nets = matched_nets(proof)
            record["all_observables_matched"] = all(
                name in nets for name in policy["observable_outputs"]
            )
            record["all_exclusions_removed"] = all(
                not any(fnmatch.fnmatchcase(net, pattern) for net in nets)
                for pattern in policy["exclude_internal"]
            )
            if (
                code == 0
                and (proof / "PASS").is_file()
                and not (proof / "FAIL").exists()
                and record["all_observables_matched"]
                and record["all_exclusions_removed"]
            ):
                record["status"] = "PROVED"
    except (OSError, subprocess.TimeoutExpired, DiagnosticError) as exc:
        record["reason"] = type(exc).__name__
    if (proof / "PASS").is_file():
        record["proof_pass_sha256"] = sha256(proof / "PASS")
    return record


def probe(
    *,
    dataset_root: Path,
    inventory_file: Path,
    design: str,
    output_dir: Path,
    execute_formal: bool = False,
    timeout: float = 300,
    match_policy: Path | None = None,
) -> dict[str, Any]:
    if not DESIGN.fullmatch(design) or timeout <= 0:
        raise OnboardingError("Invalid RTL-OPT design or timeout")
    root = dataset_root.resolve(strict=True)
    if git(root, "status", "--porcelain", "--untracked-files=normal"):
        raise OnboardingError("RTL-OPT checkout is dirty")
    inventory = json.loads(inventory_file.read_text(encoding="utf-8"))
    if inventory.get("dataset") != "RTL-OPT":
        raise OnboardingError("Inventory is not RTL-OPT")
    rev = git(root, "rev-parse", "HEAD")
    if not SHA.fullmatch(rev) or rev != inventory.get("upstream_git_revision"):
        raise OnboardingError("RTL-OPT revision differs from frozen inventory")
    if sha256(root / "LICENSE") != inventory.get("license_sha256"):
        raise OnboardingError("Dataset license differs from inventory")
    policy = None
    if match_policy is not None:
        policy = _load_match_policy(match_policy.resolve(strict=True), design, rev)
    rows = [x for x in inventory["designs"] if x["design"] == design]
    if len(rows) != 1 or rows[0].get("status") != "PAIR_FOUND_NOT_VALIDATED":
        raise OnboardingError("Design pair not available in validated inventory")
    row = rows[0]
    if len(row["suboptimal_rtl"]) != 1 or len(row["expert_reference_rtl"]) != 1:
        raise OnboardingError("This probe currently supports single-file RTL pairs")
    source_entry, expert_entry = row["suboptimal_rtl"][0], row["expert_reference_rtl"][0]
    source = checked_file(root, source_entry["path"], source_entry["sha256"])
    expert = checked_file(root, expert_entry["path"], expert_entry["sha256"])
    source_text = source.read_text(encoding="utf-8")
    expert_text = expert.read_text(encoding="utf-8")
    source_top, _ = single_module(source_text, "suboptimal")
    expert_top, expert_decl = single_module(expert_text, "expert")
    if policy is not None:
        original_outputs = _observable_ports(source_text)
        expert_outputs = _observable_ports(expert_text)
        if (
            original_outputs != expert_outputs
            or set(policy["observable_outputs"]) != original_outputs
        ):
            raise OnboardingError(
                "Match policy must declare ALL top-level outputs of both RTL files"
            )
    if source_top != expert_top:
        # A second use of the expert identifier could be a self-instantiation,
        # hierarchical reference or macro. The safe adapter refuses to guess.
        remaining = expert_text[: expert_decl.start(1)] + expert_text[expert_decl.end(1) :]
        if re.search(rf"\b{re.escape(expert_top)}\b", remaining):
            raise OnboardingError("Expert top identifier is referenced beyond its declaration")
    normalized = (
        expert_text[: expert_decl.start(1)] + source_top + expert_text[expert_decl.end(1) :]
    )
    output = output_dir.resolve()
    if output.exists():
        raise OnboardingError("Onboarding output already exists; never overwrite a probe")
    output.mkdir(parents=True, exist_ok=False)
    derived = output / "expert_normalized.v"
    derived.write_text(normalized, encoding="utf-8")
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "dataset": "RTL-OPT",
        "design": design,
        "upstream_git_revision": rev,
        "inventory_sha256": sha256(inventory_file),
        "source": {"path": source_entry["path"], "sha256": sha256(source), "top": source_top},
        "expert": {"path": expert_entry["path"], "sha256": sha256(expert), "top": expert_top},
        "normalization": {
            "kind": "TOP_MODULE_DECLARATION_ONLY",
            "derived_path": str(derived),
            "derived_sha256": sha256(derived),
            "original_expert_sha256": sha256(expert),
        },
        "physical_ppa": "BLOCKED_NO_DESIGN_SPECIFIC_VALIDATED_ORFS_ADAPTER",
        "testbench": "NOT_PROVIDED_BY_THIS_PROBE",
        "formal_equivalence": "NOT_RUN",
        "status": "STAGED_NOT_PROVEN",
    }
    if policy is not None:
        report["match_policy"] = {
            "path": str(match_policy.resolve(strict=True)),
            "sha256": sha256(match_policy.resolve(strict=True)),
            "schema_version": policy["schema_version"],
            "exclusions": policy["exclude_internal"],
            "observable_outputs": policy["observable_outputs"],
        }
    if execute_formal:
        config = DesignConfig(
            design_id=design,
            source="RTL-OPT",
            source_kind="open_source",
            top_module=source_top,
            manifest_path=output / "probe.toml",
            rtl_files=(source,),
            testbenches=(),
            source_revision=rev,
        )
        baseline = compile_rtl(config, log_dir=output / "compile_baseline", timeout=timeout)
        candidate = compile_rtl(
            replace(config, rtl_files=(derived,)),
            log_dir=output / "compile_expert",
            timeout=timeout,
        )
        report["compilation"] = {"baseline": baseline, "expert": candidate}
        if baseline["status"] == "PASS" and candidate["status"] == "PASS":
            formal = check_equivalence(
                config, candidate_files=(derived,), log_dir=output / "formal", timeout=timeout
            )
            report["formal"] = formal
            report["formal_equivalence"] = "PROVED" if formal["status"] == "PASS" else "NOT_PROVEN"
            report["proof_authority"] = "STANDARD_EQY" if formal["status"] == "PASS" else None
            if formal["status"] != "PASS" and policy is not None:
                diagnostic = _retry_with_match_policy(
                    formal=formal,
                    output=output,
                    policy=policy,
                    timeout=timeout,
                )
                report["match_policy_proof"] = diagnostic
                if diagnostic["status"] == "PROVED":
                    report["formal_equivalence"] = "PROVED"
                    report["proof_authority"] = "EQY_REPROVED_WITH_EXPLICIT_MATCH_POLICY"
        else:
            report["formal_equivalence"] = "NOT_PROVEN"
        report["status"] = (
            "FORMAL_PROVED_WITH_MATCH_POLICY_PHYSICAL_BLOCKED"
            if report.get("proof_authority") == "EQY_REPROVED_WITH_EXPLICIT_MATCH_POLICY"
            else "FORMAL_PROVED_PHYSICAL_BLOCKED"
            if report["formal_equivalence"] == "PROVED"
            else "FORMAL_NOT_PROVEN"
        )
    receipt = output / "onboarding.json"
    with receipt.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")
    return {
        "status": report["status"],
        "formal": report["formal_equivalence"],
        "physical": report["physical_ppa"],
        "output": str(receipt),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--design", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--execute-formal", action="store_true")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument(
        "--match-policy",
        type=Path,
        help="Pinned per-design EQY internal-match exclusions for a second proof",
    )
    args = parser.parse_args()
    try:
        result = probe(
            dataset_root=args.dataset_root,
            inventory_file=args.inventory,
            design=args.design,
            output_dir=args.output_dir,
            execute_formal=args.execute_formal,
            timeout=args.timeout,
            match_policy=args.match_policy,
        )
    except (OnboardingError, ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(result))
    return 0 if result["status"] != "FORMAL_NOT_PROVEN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
