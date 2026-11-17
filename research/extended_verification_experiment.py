"""Separate prospective 32-case RTL fault-mutation cohort across four designs.

This adds twenty-four *unique RTL mutants* to the original eight-case frozen
comparison. The cohort tests error-detection gates, not LLM-optimization success.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from research.verification_experiment import mutation_cases, run_experiment
from rtlbaseline.config import load_design

# Each tuple is a targeted, single-edit fault in the untouched golden RTL.
# None of these source edits changes the golden reference or self-checking TB.
# Grouping is precommitted so failures never motivate selecting only easy faults.
MUTATIONS = {
    "counter_12": (
        ("wrap_twelve", "out == 4'd11", "out == 4'd12"),
        ("wrap_nine", "out == 4'd11", "out == 4'd9"),
        ("step_two", "out <= out + 1;", "out <= out + 2;"),
        ("step_backwards", "out <= out + 1;", "out <= out - 1;"),
        ("reset_polarity", "if (!rst_n)", "if (rst_n)"),
        ("inverted_enable", "else if (valid_count)", "else if (!valid_count)"),
    ),
    "rtlopt_mac": (
        ("product_addition", "product_reg <= a_reg * b_reg;", "product_reg <= a_reg + b_reg;"),
        ("product_subtraction", "product_reg <= a_reg * b_reg;", "product_reg <= a_reg - b_reg;"),
        ("accumulator_subtraction", "acc <= acc + product_reg;", "acc <= acc - product_reg;"),
        ("accumulator_xor", "acc <= acc + product_reg;", "acc <= acc ^ product_reg;"),
        ("reset_off_by_one", "acc <= 0;", "acc <= 1;"),
        ("output_unpipelined", "z <= acc;", "z <= product_reg;"),
    ),
    "rtlopt_alu64": (
        ("or_as_and", "3'b011:  {c_out,sum} = a | b;", "3'b011:  {c_out,sum} = a & b;"),
        ("and_as_or", "3'b100:  {c_out,sum} = a & b;", "3'b100:  {c_out,sum} = a | b;"),
        ("xor_as_xnor", "3'b101:  {c_out,sum} = a ^ b;", "3'b101:  {c_out,sum} = a ~^ b;"),
        ("xnor_as_xor", "3'b110:  {c_out,sum} = a ~^ b;", "3'b110:  {c_out,sum} = a ^ b;"),
        ("sub_as_add", "3'b001:  {c_out,sum} = a - b;", "3'b001:  {c_out,sum} = a + b;"),
        ("reverse_subtract", "3'b010:  {c_out,sum} = b - a;", "3'b010:  {c_out,sum} = a - b;"),
    ),
    "rtlopt_fsm": (
        ("idle_transition_flip", "start ? S_START : S_IDLE", "start ? S_IDLE : S_START"),
        ("start_bit_1", "(data_in[0]) ? S_READ : S_ERROR", "(data_in[1]) ? S_READ : S_ERROR"),
        ("read_pattern_111", "data_in[3:1] == 3'b101", "data_in[3:1] == 3'b111"),
        ("proc2_bit_6", "(data_in[7]) ? S_PROC3 : S_WAIT", "(data_in[6]) ? S_PROC3 : S_WAIT"),
        ("proc1_add_two", "data_out = data_in + 8'h01;", "data_out = data_in + 8'h02;"),
        ("proc3_and_mask", "data_out = data_in ^ 8'hFF;", "data_out = data_in & 8'hFF;"),
    ),
}

MANIFESTS = {
    "counter_12": "benchmarks/open_source/rtllm/counter_12/design.toml",
    "rtlopt_mac": "benchmarks/open_source/rtlopt/mac/design.toml",
    "rtlopt_alu64": "benchmarks/open_source/rtlopt/alu_64bit/design.toml",
    "rtlopt_fsm": "benchmarks/open_source/rtlopt/fsm/design.toml",
}


def extended_mutation_cases(repo: Path) -> list[dict[str, Any]]:
    cases = mutation_cases(repo)
    for design_id, planned in MUTATIONS.items():
        manifest = MANIFESTS[design_id]
        config = load_design(repo / manifest)
        original = config.rtl_files[0].read_text(encoding="utf-8")
        for name, before, after in planned:
            if original.count(before) != 1 or after == before:
                raise ValueError(f"Frozen mutation anchor missing or ambiguous: {design_id}/{name}")
            changed = original.replace(before, after, 1)
            cases.append(
                {
                    "case_id": f"{design_id}__{name}",
                    "manifest": manifest,
                    "source": changed,
                    "known_faulty": True,
                    "mutation": f"Single edit: {before!r} -> {after!r}",
                    "source_kind": "PRE_REGISTERED_RTL_MUTATION",
                    "golden_source_sha256": hashlib.sha256(original.encode()).hexdigest(),
                }
            )
    hashes = [hashlib.sha256(c["source"].encode()).hexdigest() for c in cases]
    if len(cases) != 32 or len(set(hashes)) != 32:
        raise ValueError("Frozen extended cohort requires 32 distinct RTL cases")
    if sum(c["known_faulty"] for c in cases) != 30:
        raise ValueError("Extended cohort must include 30 faulty cases and two controls")
    return cases


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--timeout", type=float, default=90)
    p.add_argument("--execute", action="store_true")
    args = p.parse_args()
    cases = extended_mutation_cases(args.repo)
    if not args.execute:
        print(json.dumps({"status": "FROZEN_PLAN_ONLY", "cases": len(cases)}))
        return 0
    report = run_experiment(
        args.repo,
        args.output,
        timeout=args.timeout,
        selected_cases=cases,
        cohort="extended_32_four_design",
    )
    print(json.dumps(report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
