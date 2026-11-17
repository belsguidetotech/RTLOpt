"""Backward-compatible fixture parsing without weakening new explicit profiles."""

from pathlib import Path

import pytest

from rtlbaseline.backends.physical_profiles import (
    COMBINATIONAL_IO,
    SINGLE_CLOCK,
    get_profile,
    metrics_for,
    validate_sdc,
)


@pytest.mark.parametrize(
    "clock",
    [
        "create_clock -period 10 clk\n",
        "create_clock -period 10.0\n",
    ],
)
def test_untyped_legacy_clock_fixtures_pass_only_with_compatibility(
    tmp_path: Path, clock: str
) -> None:
    sdc = tmp_path / "legacy.sdc"
    sdc.write_text(clock)
    validate_sdc(SINGLE_CLOCK, sdc, 10, legacy_untyped=True)
    with pytest.raises(ValueError, match="clock driven by a port"):
        validate_sdc(SINGLE_CLOCK, sdc, 10)


def test_explicit_clock_mode_stays_strict(tmp_path: Path) -> None:
    sdc = tmp_path / "clock.sdc"
    sdc.write_text("create_clock -period 10 [get_ports clk]\n")
    validate_sdc(SINGLE_CLOCK, sdc, 10)
    with pytest.raises(ValueError, match="virtual timing clock"):
        validate_sdc(COMBINATIONAL_IO, sdc, 10)


def test_legacy_contract_retains_five_metrics() -> None:
    assert get_profile({"physical": {}}) == SINGLE_CLOCK
    assert len(metrics_for(SINGLE_CLOCK)) == 5
    assert set(metrics_for(COMBINATIONAL_IO)) == {
        "final_stdcell_area_um2",
        "setup_wns_ns",
        "estimated_power_mw",
    }


def test_unknown_profile_still_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported physical profile"):
        get_profile({"physical": {"profile": "unknown"}})
