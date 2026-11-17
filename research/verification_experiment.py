"""Execute the authoritative RTLRecipe eight-family/fourteen-check mutation audit.

This bounded local EDA experiment uses injected faults and historical controls;
it is not a physical optimization campaign or an independent ablation trial.
Missing assertion, formal, physical, or energy evidence never becomes PASS.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import time
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from agents.physical_selection import classify_physical_evaluation
from agents.schemas import EvaluationResult
from rtlbaseline.backends.base import get_tool_version, run_tool, sha256_file
from rtlbaseline.config import load_design
from rtlbaseline.stages.compile import compile_rtl
from rtlbaseline.stages.equivalence import check_equivalence
from rtlbaseline.stages.simulation import simulate_rtl
from rtlbaseline.stages.synthesis import synthesize_generic
from scripts.physical.verify_candidate import validate_design_contract

PROTOCOL_PATH = Path("research/protocols/rtlrecipe_8families_14checks.yaml")
PROTOCOL_STATUS = "USER_SUPPLIED_AUTHORITATIVE_MAPPING"
STATUS_VOCABULARY = {"PASS", "FAIL", "NOT_RUN", "UNAVAILABLE", "NOT_APPLICABLE"}
PROTOCOL = yaml.safe_load(PROTOCOL_PATH.read_text())
CHECKS = tuple(
    (check["id"], family["id"]) for family in PROTOCOL["families"] for check in family["checks"]
)


def mutation_cases(repo: Path) -> list[dict[str, Any]]:
    counter_manifest = "benchmarks/open_source/rtllm/counter_12/design.toml"
    alu_manifest = "benchmarks/open_source/rtlopt/alu_64bit/design.toml"
    counter = load_design(repo / counter_manifest).rtl_files[0].read_text()
    alu = load_design(repo / alu_manifest).rtl_files[0].read_text()
    cases = []
    for name, original, modified in (
        ("syntax_truncation", "endmodule", ""),
        ("wrong_modulus", "out == 4'd11", "out == 4'd10"),
        ("wrong_reset", "out <= 4'b0000", "out <= 4'b0001"),
        ("ignore_enable", "else if (valid_count)", "else if (1'b1)"),
        ("wrong_hold", "out <= out;", "out <= out + 1;"),
    ):
        if original not in counter:
            raise ValueError(f"Mutation anchor missing: {name}")
        cases.append(
            {
                "case_id": name,
                "manifest": counter_manifest,
                "source": counter.replace(original, modified, 1),
                "known_faulty": True,
                "mutation": f"Replace {original!r} with {modified!r}",
            }
        )
    cases.append(
        {
            "case_id": "preserved_counter_control",
            "manifest": counter_manifest,
            "source": (repo / "physical/candidates/counter12_9d6237ee2769.v").read_text(),
            "known_faulty": False,
            "mutation": "Unmodified historical candidate control",
        }
    )
    # A constructive, nonzero arithmetic counterexample identifies this fault.
    # The frozen testbench is never edited or augmented with this witness.
    trigger = "if (a == 64'hdeadbeefcafef00d && b == 64'h13579bdf2468ace0 && Oper == 0) sum = 0;"
    cases.append(
        {
            "case_id": "rare_alu_fault",
            "manifest": alu_manifest,
            "source": alu.replace("    endcase", "    endcase\n    " + trigger, 1),
            "known_faulty": True,
            "mutation": trigger,
            "constructive_counterexample": {
                "a_hex": "deadbeefcafef00d",
                "b_hex": "13579bdf2468ace0",
                "opcode": 0,
                "reference_sum_hex": f"{(0xDEADBEEFCAFEF00D + 0x13579BDF2468ACE0) % 2**64:016x}",
                "mutant_sum_hex": "0000000000000000",
                "basis": "Injected arithmetic fault; witness is not a formal proof run",
            },
        }
    )
    cases.append(
        {
            "case_id": "preserved_alu_control",
            "manifest": alu_manifest,
            "source": (repo / "physical/candidates/rtlopt_alu64_f530cb87c22f.v").read_text(),
            "known_faulty": False,
            "mutation": "Unmodified historical candidate control",
        }
    )
    return cases


def _status(result: dict[str, Any]) -> dict[str, Any]:
    raw = result["status"]
    normalized = raw if raw in STATUS_VOCABULARY else "NOT_RUN"
    return {
        "status": normalized,
        "tool_status": raw,
        "applicable": True,
        "reason": result.get("reason")
        or result.get("error")
        or ("Tool did not establish a conclusive result" if normalized == "NOT_RUN" else None),
    }


def _formal_check(formal: dict[str, Any]) -> dict[str, Any]:
    """Count only SHA-bound SAT witnesses as demonstrated formal inequivalence."""
    status = _status(formal)
    status["counterexample_artifacts"] = []
    if formal.get("status") != "NOT_PROVEN":
        return status
    directory = formal.get("eqy_output_directory")
    if not isinstance(directory, str):
        return status
    root = Path(directory)
    if root.is_symlink() or not root.is_dir():
        return status
    witnesses = []
    for candidate in sorted(root.rglob("trace.vcd")):
        if (
            candidate.is_symlink()
            or not candidate.is_file()
            or not candidate.resolve().is_relative_to(root.resolve())
            or candidate.stat().st_size == 0
        ):
            continue
        run_log = candidate.parent / "run.log"
        if (
            not run_log.is_file()
            or run_log.is_symlink()
            or "SAT model to VCD file" not in run_log.read_text(errors="replace")
        ):
            continue
        witnesses.append({"path": str(candidate), "sha256": sha256_file(candidate)})
    if witnesses:
        status.update(
            status="FAIL",
            reason="EQY SAT counterexample witness retained; inequivalence detected",
            counterexample_artifacts=witnesses,
        )
    else:
        status.update(
            status="NOT_RUN",
            reason="EQY did not prove equivalence; no validated counterexample retained",
        )
    return status


def pareto_check(result: EvaluationResult | None, *, cosmetic_duplicate: bool = False) -> dict:
    """Reuse the independent routed metric selector; absent evidence is unavailable."""
    if cosmetic_duplicate:
        return {
            "status": "FAIL",
            "applicable": True,
            "reason": "Cosmetic duplicate cannot be an independent improvement",
        }
    if result is None:
        return {
            "status": "UNAVAILABLE",
            "applicable": True,
            "reason": "No formally gated matched post-route EvaluationResult",
        }
    selection = classify_physical_evaluation(result)
    status = {
        "IMPROVEMENT": "PASS",
        "TRADEOFF": "FAIL",
        "NO_GAIN": "FAIL",
        "INCOMPLETE": "UNAVAILABLE",
        "INELIGIBLE": "NOT_RUN",
    }[selection.status]
    return {
        "status": status,
        "applicable": True,
        "selection": selection.as_dict(),
        "reason": selection.reason,
    }


def _quote(path: Path) -> str:
    text = str(path.resolve(strict=True))
    if any(c in text for c in ('"', "\n", "\r")):
        raise ValueError("Unsupported source path")
    return '"' + text + '"'


def _ports(source: Path, top: str, work: Path, name: str, timeout: float) -> tuple[dict, dict]:
    output = work / f"{name}.json"
    script = work / f"{name}.ys"
    script.write_text(
        f"read_verilog -sv {_quote(source)}\nhierarchy -check -top {top}\nproc\n"
        f'write_json "{output}"\n'
    )
    result = run_tool(
        ["yosys", "-s", str(script)], cwd=work, log_dir=work, name=name, timeout=timeout
    )
    if result.status != "PASS":
        return {}, result.to_dict()
    ports = json.loads(output.read_text())["modules"][top]["ports"]
    return {
        name: {"direction": port["direction"], "width": len(port["bits"])}
        for name, port in ports.items()
    }, result.to_dict()


def _frozen_inputs(repo: Path, manifest: str) -> dict[str, str]:
    reference = load_design(repo / manifest)
    physical_profiles = {
        "counter_12": "configs/toolchains/openroad_orfs.toml",
        "rtlopt_mac": "configs/toolchains/rtlopt_mac_orfs.toml",
        "rtlopt_alu64": "configs/toolchains/rtlopt_alu64_orfs.toml",
        "rtlopt_fsm": "configs/toolchains/rtlopt_fsm_orfs.toml",
    }
    pins = physical_profiles[reference.design_id]
    validate_design_contract(repo, manifest_path=manifest, pins_file=pins)
    import tomllib

    physical = tomllib.loads((repo / pins).read_text())["design"]
    paths = [
        reference.manifest_path,
        *reference.rtl_files,
        *reference.testbenches,
        repo / pins,
        repo / physical["config"],
        repo / physical["constraints"],
    ]
    paths += [
        path
        for path in (reference.specification, reference.constraints, reference.workload)
        if path is not None
    ]
    return {str(path.relative_to(repo)): sha256_file(path) for path in paths}


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    faulty = [r for r in records if r["known_faulty"]]
    counts = {}
    for name, family in CHECKS:
        statuses = Counter(r["checks"][name]["status"] for r in records)
        counts[name] = {
            "family": family,
            "applicable": sum(r["checks"][name]["applicable"] for r in records),
            **{status.lower(): statuses[status] for status in sorted(STATUS_VOCABULARY)},
        }
    complete = [r for r in faulty if r["full_gate_executed"]]
    return {
        "kind": "DETERMINISTIC_MUTATION_LOCAL_EDA",
        "protocol_status": PROTOCOL_STATUS,
        "cases": len(records),
        "known_faulty_cases": len(faulty),
        "weak_screening_definition": "T2.C2 compilation and T3.C4 frozen simulation PASS",
        "full_gate_definition": "Every applicable authoritative check PASS; unavailable is a safety block, not detection",
        "weak_false_acceptances": sum(r["weak_accepted"] for r in faulty),
        "weak_false_acceptance_rate": sum(r["weak_accepted"] for r in faulty) / len(faulty)
        if faulty
        else None,
        "weak_detected_faults": sum(r["weak_detected_fault"] for r in faulty),
        "formal_sat_counterexample_faults": sum(
            r["checks"]["T4.C6"]["status"] == "FAIL" for r in faulty
        ),
        "formal_proved_control_cases": sum(
            r["checks"]["T4.C6"]["status"] == "PASS" for r in records if not r["known_faulty"]
        ),
        "formal_proof_attempted_cases": sum(
            r["checks"]["T4.C6"].get("tool_status") not in (None, "NOT_RUN", "UNAVAILABLE")
            for r in records
        ),
        "observed_authoritative_check_detected_faults": sum(
            r["observed_authoritative_check_detected_fault"] for r in faulty
        ),
        "observed_authoritative_check_detection_rate_lower_bound": sum(
            r["observed_authoritative_check_detected_fault"] for r in faulty
        )
        / len(faulty)
        if faulty
        else None,
        "full_gate_executed_faulty_cases": len(complete),
        "full_suite_detection_rate": (
            sum(r["observed_authoritative_check_detected_fault"] for r in complete) / len(complete)
            if complete
            else None
        ),
        "observed_detection_interpretation": "Lower bound from executed authoritative checks; complete suite unavailable",
        "full_false_acceptance_rate": sum(r["full_accepted"] for r in complete) / len(complete)
        if complete
        else None,
        "full_screening_safety_blocks": sum(not r["full_accepted"] for r in records),
        "missing_check_blocks_are_not_fault_detections": True,
        "weak_elapsed_seconds": sum(r["weak_elapsed_seconds"] for r in records),
        "additional_gate_elapsed_seconds": sum(
            r["additional_gate_elapsed_seconds"] for r in records
        ),
        "coverage": counts,
        "limitations": [
            "Authoritative taxonomy supplied by operator; unavailable implementations remain explicitly unavailable",
            "Deterministic injected faults are not independent optimization trials",
            "Local simulation false acceptance is measured against known injected fault labels",
            "Diagnostic EQY runs on every compilable mutation, including simulation failures; this does not permit PPA",
            "Only retained EQY SAT VCD witnesses count as formal inequivalence; NOT_PROVEN alone is inconclusive",
            "No claim that unavailable assertion coverage, DRC or physical checks detected a fault",
            "C13 measures bounded local runtime only; memory/GPU/cost utilization not measured",
        ],
    }


def run_experiment(
    repo: Path,
    output: Path,
    *,
    timeout: float = 60,
    selected_cases: list[dict[str, Any]] | None = None,
    cohort: str = "original_eight_case",
) -> dict[str, Any]:
    if not 0 < timeout <= 3600:
        raise ValueError("Per-stage timeout must be positive and at most 3600 seconds")
    repo = repo.resolve(strict=True)
    output = output.resolve()
    cases = mutation_cases(repo) if selected_cases is None else selected_cases
    if not cases or len({item["case_id"] for item in cases}) != len(cases):
        raise ValueError("Mutation case identities must be unique and nonempty")
    source_hashes = [hashlib.sha256(c["source"].encode()).hexdigest() for c in cases]
    if len(set(source_hashes)) != len(source_hashes):
        raise ValueError("Duplicate mutant RTL bytes are not independent cases")
    output.mkdir(parents=True, exist_ok=False)
    frozen_by_manifest = {
        case["manifest"]: _frozen_inputs(repo, case["manifest"]) for case in cases
    }
    plan = {
        "schema_version": "1.0",
        "kind": "OFFLINE_VERIFICATION_PREREGISTRATION",
        "cohort": cohort,
        "protocol_path": str(PROTOCOL_PATH),
        "protocol_sha256": sha256_file(repo / PROTOCOL_PATH),
        "implementation_sha256": sha256_file(Path(__file__)),
        "per_stage_timeout_seconds": timeout,
        "case_wall_budget_seconds": 8 * timeout,
        "frozen_inputs": frozen_by_manifest,
        "cases": [
            {
                **{k: v for k, v in case.items() if k != "source"},
                "candidate_sha256": hashlib.sha256(case["source"].encode()).hexdigest(),
            }
            for case in cases
        ],
    }
    plan_path = output / "plan.json"
    with plan_path.open("x", encoding="utf-8") as handle:
        json.dump(plan, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")
    records = []
    for case in cases:
        reference = load_design(repo / case["manifest"])
        frozen = frozen_by_manifest[case["manifest"]]
        case_started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="rtlrecipe-verification-") as scratch:
            work = Path(scratch)
            candidate = work / "candidate.v"
            candidate.write_text(case["source"])
            config = replace(reference, rtl_files=(candidate,))
            checks = {
                name: {
                    "status": "NOT_RUN",
                    "reason": "Prerequisite did not pass",
                    "applicable": True,
                }
                for name, _ in CHECKS
            }
            raw_results = []
            started = time.perf_counter()
            compilation = compile_rtl(config, log_dir=work / "compilation", timeout=timeout)
            checks["T2.C2"] = _status(compilation)
            raw_results.append(compilation)
            simulation = None
            if compilation["status"] == "PASS":
                bench_top_and_marker = {
                    "counter_12": ("counter_12_tb", "Your Design Passed"),
                    "rtlopt_mac": ("rtlopt_mac_tb", "RTLRECIPE_MAC_PASS"),
                    "rtlopt_alu64": ("rtlopt_alu64_tb", "RTLRECIPE_ALU64_PASS"),
                    "rtlopt_fsm": ("rtlopt_fsm_tb", "RTLRECIPE_FSM_PASS"),
                }
                top, marker = bench_top_and_marker[reference.design_id]
                simulation = simulate_rtl(
                    config,
                    testbench_top=top,
                    success_marker=marker,
                    log_dir=work / "simulation",
                    timeout=timeout,
                )
                checks["T3.C4"] = _status(simulation)
                raw_results.append(simulation)
            weak_elapsed = time.perf_counter() - started
            weak_pass = (
                compilation["status"] == "PASS"
                and simulation is not None
                and simulation["status"] == "PASS"
            )
            extra_started = time.perf_counter()
            # Dedicated assertion/coverage is never inferred from testbench PASS.
            checks["T3.C5"] = {
                "status": "UNAVAILABLE",
                "applicable": True,
                "reason": "No dedicated assertion/coverage harness and goals configured",
            }
            if compilation["status"] == "PASS":
                reference_ports, rp = _ports(
                    reference.rtl_files[0], reference.top_module, work, "reference_ports", timeout
                )
                candidate_ports, cp = _ports(
                    candidate, reference.top_module, work, "candidate_ports", timeout
                )
                raw_results.extend((rp, cp))
                checks["T1.C1"] = {
                    "status": "PASS"
                    if rp["status"] == cp["status"] == "PASS" and reference_ports == candidate_ports
                    else "FAIL",
                    "applicable": True,
                    "reference_interface": reference_ports,
                    "candidate_interface": candidate_ports,
                    "scope": "Specification, manifest, golden, candidate provenance, testbench, physical config/pins/SDC hashes and top port widths/directions",
                }
                lint = work / "lint.ys"
                lint.write_text(
                    f"read_verilog -sv {_quote(candidate)}\nhierarchy -check -top {reference.top_module}\nproc\ncheck -assert\n"
                )
                lint_result = run_tool(
                    ["yosys", "-s", str(lint)],
                    cwd=work,
                    log_dir=work / "lint",
                    name="structural_lint",
                    timeout=timeout,
                )
                checks["T2.C3"] = _status(lint_result.to_dict())
                checks["T2.C3"]["scope"] = "Yosys structural lint only; no style completeness claim"
                raw_results.append(lint_result.to_dict())
            if compilation["status"] == "PASS":
                # Diagnostic EQY is run on every compilable mutation, even when
                # simulation failed. It does not grant permission for physical PPA.
                formal = check_equivalence(
                    reference,
                    candidate_files=(candidate,),
                    log_dir=work / "formal",
                    timeout=timeout,
                )
                checks["T4.C6"] = _formal_check(formal)
                raw_results.append(formal)
            if weak_pass:
                # Independent diagnostic synthesis; missing proof never authorizes PPA.
                synthesis = synthesize_generic(config, log_dir=work / "synthesis", timeout=timeout)
                checks["T5.C7"] = _status(synthesis)
                raw_results.append(synthesis)
            for name in ("T5.C8", "T6.C9", "T6.C10", "T7.C11", "T7.C12"):
                checks[name] = {
                    "status": "UNAVAILABLE",
                    "applicable": True,
                    "reason": "No authorized matched-library, routed/DRC, or representative activity evidence supplied",
                }
            checks["T8.C14"] = pareto_check(None)
            # Compile-rejected syntax has no valid interface; provenance is intact,
            # but the aggregate C1 check cannot be passed without an interface map.
            if compilation["status"] != "PASS":
                checks["T1.C1"] = {
                    "status": "NOT_RUN",
                    "applicable": True,
                    "reason": "Hashes retained; malformed RTL prevented complete interface check",
                }
            if any(sha256_file(repo / path) != digest for path, digest in frozen.items()):
                checks["T1.C1"] = {
                    "status": "FAIL",
                    "applicable": True,
                    "reason": "Frozen input hash changed",
                }
            candidate_matches = (
                sha256_file(candidate) == hashlib.sha256(case["source"].encode()).hexdigest()
            )
            if not candidate_matches:
                checks["T1.C1"] = {
                    "status": "FAIL",
                    "applicable": True,
                    "reason": "Candidate differs from preregistered mutation",
                }
            observed_case_seconds = time.perf_counter() - case_started

            def timed_out(item):
                return item.get("status") == "TIMEOUT" or any(
                    isinstance(item.get(key), dict) and item[key].get("status") == "TIMEOUT"
                    for key in ("execution", "compilation")
                )

            checks["T8.C13"] = {
                "status": "FAIL"
                if observed_case_seconds > plan["case_wall_budget_seconds"]
                or any(timed_out(item) for item in raw_results)
                else "PASS",
                "applicable": True,
                "observed_case_wall_seconds": round(observed_case_seconds, 6),
                "case_wall_budget_seconds": plan["case_wall_budget_seconds"],
                "per_stage_timeout_seconds": timeout,
                "scope": "Local elapsed runtime and subprocess timeout limits; memory/GPU and monetary cost unavailable",
            }
            elapsed = time.perf_counter() - extra_started
            evidence = output / "evidence" / case["case_id"]
            evidence.mkdir(parents=True)
            retained = []
            for path in sorted(work.rglob("*")):
                if path.is_file() and (
                    path.suffix in {".log", ".v", ".ys", ".eqy", ".vcd"}
                    or path.name in {"PASS", "FAIL"}
                ):
                    destination = evidence / path.relative_to(work)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, destination)
                    retained.append(
                        {
                            "path": str(destination.relative_to(output)),
                            "sha256": sha256_file(destination),
                        }
                    )
            records.append(
                {
                    **{key: value for key, value in case.items() if key != "source"},
                    "design_id": reference.design_id,
                    "frozen_reference_sha256": frozen,
                    "candidate_sha256": sha256_file(candidate),
                    "checks": checks,
                    "evidence": retained,
                    "weak_accepted": weak_pass,
                    "weak_detected_fault": any(
                        checks[name]["status"] == "FAIL" for name in ("T2.C2", "T3.C4")
                    ),
                    "observed_authoritative_check_detected_fault": any(
                        c["status"] == "FAIL" for c in checks.values()
                    ),
                    "full_accepted": all(
                        c["status"] in {"PASS", "NOT_APPLICABLE"} for c in checks.values()
                    ),
                    "full_gate_executed": all(
                        c["status"] not in {"NOT_RUN", "UNAVAILABLE"} for c in checks.values()
                    ),
                    "weak_elapsed_seconds": round(weak_elapsed, 6),
                    "additional_gate_elapsed_seconds": round(elapsed, 6),
                }
            )
    result = {
        "schema_version": "2.0",
        "kind": "RTLRECIPE_OFFLINE_VERIFICATION_EXPERIMENT",
        "cohort": cohort,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "protocol_status": PROTOCOL_STATUS,
        "paper_protocol_location": str(PROTOCOL_PATH),
        "protocol_sha256": plan["protocol_sha256"],
        "preregistration_sha256": sha256_file(plan_path),
        "tool_versions": {
            name: get_tool_version([name, flag], cwd=repo)
            for name, flag in (
                ("iverilog", "-V"),
                ("yosys", "-V"),
                ("eqy", "--version"),
                ("openroad", "-version"),
            )
        },
        "records": records,
        "summary": summarize(records),
    }
    with (output / "verification.json").open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--timeout", type=float, default=60)
    args = parser.parse_args()
    if not args.execute:
        print(
            json.dumps(
                {
                    "status": "DRY_RUN_NO_EDA",
                    "cases": len(mutation_cases(args.repo)),
                    "protocol_status": PROTOCOL_STATUS,
                }
            )
        )
        return 0
    result = run_experiment(args.repo, args.output, timeout=args.timeout)
    print(json.dumps(result["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
