"""F09 contract regression tests; synthetic evidence is not a physical measurement."""

import tomllib
from pathlib import Path

import pytest

from rtlbaseline.backends.cdc_physical import (
    CLOCKS,
    CROSSINGS,
    DIRECTIONS,
    POLICY,
    REG_BITS,
    TIMING_METRICS,
    canonical_sdc,
    parse_timing,
    validate_final_sdc,
    validate_identity,
    validate_pins,
    validate_source_sdc,
)


def sample_rows():
    rows = ["RTLRECIPE_CDC_STA_V1\trcx\tns"]
    rows.extend(f"CLOCK\t{c}\t{p}\t{REG_BITS[c]}" for c, p in CLOCKS.items())
    rows.extend(f"INTRA\t{c}\t{k}\t2.0\t{c}_a\t{c}_z" for c in CLOCKS for k in ("setup", "hold"))
    rows.extend(f"DIRECTION\t{a}\t{b}\t1.0\t{a}_a\t{b}_z" for a, b in DIRECTIONS)
    rows.extend(
        f"CROSS\t{n}\t{i}\t{a}\t{b}\t{n}_{i}\t3.0\t{n}_launch_{i}\t{n}_capture_{i}"
        for n, (a, b, w) in CROSSINGS.items()
        for i in range(w)
    )
    return rows + ["END"]


def parse(tmp_path, rows):
    p = tmp_path / "sta.tsv"
    p.write_text("\n".join(rows) + "\n")
    return parse_timing(p)


def test_cdc_valid_timing(tmp_path):
    report = parse(tmp_path, sample_rows())
    assert report["status"] == "PASS"
    assert set(report["metrics"]) == set(TIMING_METRICS)
    assert len(report["crossing_bits"]["async_data"]) == 32
    assert report["metrics"]["async_data_max_delay_slack_ns"] == 3.0


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_bit",
        "duplicate_bit",
        "wrong_clock",
        "shared_capture",
        "no_rcx",
        "no_end",
        "nan",
        "negative_period",
        "bad_direction",
        "missing_domain",
        "bad_count",
        "shared_launch",
    ],
)
def test_cdc_rejects_invalid_timing(tmp_path, mutation):
    rows = sample_rows()
    i = next(i for i, row in enumerate(rows) if row.startswith("CROSS\tasync_data\t31\t"))
    if mutation == "missing_bit":
        rows.pop(i)
    elif mutation == "duplicate_bit":
        rows.insert(i, rows[i])
    elif mutation == "wrong_clock":
        rows[i] = rows[i].replace("src_clk_i\tdst_clk_i", "dst_clk_i\tdst_clk_i")
    elif mutation == "shared_capture":
        rows[i] = rows[i].replace("async_data_capture_31", "async_data_capture_30")
    elif mutation == "shared_launch":
        rows[i] = rows[i].replace("async_data_launch_31", "async_data_launch_30")
    elif mutation == "no_rcx":
        rows[0] = rows[0].replace("rcx", "global_routing")
    elif mutation == "no_end":
        rows.pop()
    elif mutation == "nan":
        rows[i] = rows[i].replace("\t3.0\t", "\tNaN\t")
    elif mutation == "negative_period":
        rows[1] = rows[1].replace("30.0", "-30.0")
    elif mutation == "bad_direction":
        rows[7] = rows[7].replace("\t1.0\t", "\t5.0\t")
    elif mutation == "missing_domain":
        rows.pop(3)
    elif mutation == "bad_count":
        rows[1] = rows[1].replace("\t35", "\t34")
    with pytest.raises(ValueError):
        parse(tmp_path, rows)


def test_cdc_negative_slack_not_pass(tmp_path):
    rows = sample_rows()
    rows[7] = rows[7].replace("\t1.0\t", "\t-0.5\t")
    assert parse(tmp_path, rows)["status"] == "FAIL"


def test_cdc_exact_sdc(tmp_path):
    sdc = tmp_path / "constraint.sdc"
    sdc.write_text(canonical_sdc())
    validate_source_sdc(sdc, 30.0)
    assert validate_final_sdc(canonical_sdc()) == CLOCKS
    sdc.write_text(canonical_sdc() + "set_clock_groups -asynchronous\n")
    with pytest.raises(ValueError):
        validate_source_sdc(sdc, 30.0)


@pytest.mark.parametrize(
    "change",
    [
        "missing_clock",
        "wrong_period",
        "mask_max",
        "no_max",
        "wrong_max",
        "duplicate_max",
        "unrelated_false",
        "clock_groups",
        "disable_timing",
        "min_delay",
    ],
)
def test_cdc_final_sdc_rejects_masking(change):
    s = canonical_sdc()
    if change == "missing_clock":
        s = "\n".join(
            line for line in s.splitlines() if not line.startswith("create_clock -name dst")
        )
    elif change == "wrong_period":
        s = s.replace("-period 70.0", "-period 71.0")
    elif change == "mask_max":
        s = s.replace("set_false_path -hold", "set_false_path")
    elif change == "no_max":
        s = "\n".join(line for line in s.splitlines() if not line.startswith("set_max_delay"))
    elif change == "wrong_max":
        s = s.replace("[get_clocks dst_clk_i] 30.0", "[get_clocks dst_clk_i] 35.0")
    elif change == "duplicate_max":
        s += "\n" + next(line for line in s.splitlines() if line.startswith("set_max_delay"))
    elif change == "unrelated_false":
        s += "\nset_false_path -from [get_ports src_data_i*]\n"
    elif change == "clock_groups":
        s += "\nset_clock_groups -asynchronous -group [get_clocks src_clk_i] -group [get_clocks dst_clk_i]\n"
    elif change == "disable_timing":
        s += "\nset_disable_timing foo\n"
    elif change == "min_delay":
        s += "\nset_min_delay 0\n"
    with pytest.raises(ValueError):
        validate_final_sdc(s)


def test_cdc_identity_guard():
    validate_identity("a", "a")
    with pytest.raises(ValueError):
        validate_identity("a", "b")


def test_cdc_pins():
    path = Path(__file__).resolve().parents[1] / "configs/toolchains/cdc_2phase_32_orfs.toml"
    pins = tomllib.loads(path.read_text())
    validate_pins(pins)
    assert pins["physical"]["qualification_policy"] == POLICY
    pins["physical"]["clocks_ns"]["dst_clk_i"] = 30.0
    with pytest.raises(ValueError):
        validate_pins(pins)


def test_cdc_rejects_payload_req_alias(tmp_path):
    rows = sample_rows()
    i = next(i for i, row in enumerate(rows) if row.startswith("CROSS\tasync_data\t31\t"))
    rows[i] = rows[i].replace("async_data_capture_31", "async_req_capture_0")
    with pytest.raises(ValueError):
        parse(tmp_path, rows)


@pytest.mark.parametrize("mode", ["ok", "missing_bit", "wrong_count", "no_rcx"])
def test_cdc_tcl_hook_mocked(tmp_path, mode):
    import shutil
    import subprocess

    tcl = shutil.which("tclsh")
    if tcl is None:
        pytest.skip("Tcl interpreter not available")
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            tcl,
            str(root / "tests/fixtures/f09_mock_sta.tcl"),
            str(tmp_path),
            mode,
            str(root / "scripts/physical/cdc_post_route.tcl"),
        ],
        text=True,
        capture_output=True,
        timeout=30,
    )
    if mode == "ok":
        assert result.returncode == 0, result.stdout + result.stderr
        assert parse_timing(tmp_path / "reports/rtlrecipe_cdc_sta.tsv")["status"] == "PASS"
    else:
        assert result.returncode != 0
        assert "F09" in result.stderr


@pytest.mark.parametrize(
    "serialized",
    [
        "set_false_path -from [list [get_ports {src_rst_ni}] [get_ports {dst_rst_ni}]]",
        "set_false_path -from [list [get_ports {dst_rst_ni}] [get_ports {src_rst_ni}]]",
        "set_false_path -from [get_ports {src_rst_ni dst_rst_ni}]",
        "set_false_path "
        + chr(92)
        + "\n    -from [list [get_ports {dst_rst_ni}] "
        + chr(92)
        + "\n    [get_ports {src_rst_ni}]]",
    ],
)
def test_cdc_final_sdc_exact_coalesced_reset_inventory(serialized):
    source = canonical_sdc().replace("set_false_path -from [get_ports src_rst_ni]\n", "")
    source = source.replace("set_false_path -from [get_ports dst_rst_ni]\n", serialized + "\n")
    assert validate_final_sdc(source) == CLOCKS


@pytest.mark.parametrize(
    "serialized",
    [
        "set_false_path -from [list [get_ports src_rst_ni] [get_ports src_rst_ni]]",
        "set_false_path -from [list [get_ports src_rst_ni] [get_ports src_data_i*]]",
        "set_false_path -from [get_ports {src_rst_ni dst_rst_ni src_valid_i}]",
        "set_false_path -from [get_ports {src_rst_ni dst_rst_ni}] -to [all_registers]",
        "set_false_path -setup -from [get_ports {src_rst_ni dst_rst_ni}]",
        "set_false_path -from [get_pins {src_rst_ni dst_rst_ni}]",
        "set_false_path -from [all_inputs]",
        "set_false_path -from [get_ports {src_rst_ni dst_rst_ni}]\nset_false_path -from [get_ports dst_rst_ni]",
    ],
)
def test_cdc_final_sdc_rejects_nonidentical_reset_inventory(serialized):
    source = canonical_sdc().replace("set_false_path -from [get_ports src_rst_ni]\n", "")
    source = source.replace("set_false_path -from [get_ports dst_rst_ni]\n", serialized + "\n")
    with pytest.raises(ValueError, match="Unexpected reset or broad timing exception"):
        validate_final_sdc(source)
