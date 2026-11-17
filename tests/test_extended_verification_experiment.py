"""The 32-case verification expansion is independent of the original 8-case record."""

import hashlib
import shutil
from collections import Counter
from pathlib import Path

import pytest

from research.extended_verification_experiment import MANIFESTS, MUTATIONS, extended_mutation_cases
from research.verification_experiment import run_experiment

REPO = Path(__file__).resolve().parents[1]


def test_frozen_32_cases_are_unique_and_cover_four_designs():
    cases = extended_mutation_cases(REPO)
    assert len(cases) == 32
    assert sum(c["known_faulty"] for c in cases) == 30
    assert len({c["case_id"] for c in cases}) == 32
    assert len({hashlib.sha256(c["source"].encode()).hexdigest() for c in cases}) == 32
    assert {c["manifest"] for c in cases} == set(MANIFESTS.values())
    assert {key: len(value) for key, value in MUTATIONS.items()} == dict.fromkeys(MUTATIONS, 6)
    names = Counter(c["case_id"].split("__")[0] for c in cases if "__" in c["case_id"])
    assert names == Counter({name: 6 for name in MUTATIONS})


@pytest.mark.skipif(
    any(shutil.which(tool) is None for tool in ("iverilog", "vvp", "yosys")),
    reason="Icarus/Yosys not installed",
)
def test_one_extended_mac_mutation_runs_local_compiler_and_testbench(tmp_path):
    candidate = next(
        case
        for case in extended_mutation_cases(REPO)
        if case["case_id"] == "rtlopt_mac__output_unpipelined"
    )
    report = run_experiment(
        REPO,
        tmp_path / "mac_fault",
        selected_cases=[candidate],
        cohort="synthetic_unit_mac_case",
        timeout=30,
    )
    row = report["records"][0]
    assert report["cohort"] == "synthetic_unit_mac_case"
    assert row["checks"]["T2.C2"]["status"] == "PASS"
    assert row["checks"]["T3.C4"]["status"] == "FAIL"
    assert not row["weak_accepted"]
    assert row["checks"]["T8.C14"]["status"] == "UNAVAILABLE"
